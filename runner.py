#!/usr/bin/env python3
"""Single-file TX runner: run a TX command manually or from a CSV schedule.

This script is self-contained (stdlib only) so it can be dropped into any
environment and run directly with `python runner.py ...`. See README.md for
usage.
"""

from __future__ import annotations

import csv
import logging
import math
import shlex
import signal
import subprocess
import threading
import typing
from cmd import Cmd
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import sleep
from zoneinfo import ZoneInfo


TxMode = typing.Literal["main", "manual"]
TxState = typing.Literal["idle", "running", "stopping"]
# StopReason = typing.Literal["manual", "schedule", "runner_stop"]
StopReason = typing.Literal[
    "manual",
    "schedule",
    "schedule_preempt", # added for early stop due to next pass; schedule should always have precedence over manual
    "runner_stop",  
]
LOCAL_TZ = ZoneInfo("America/Chicago")

# --- time utilities ---------------------------------------------------------


def fmt_local(timestamp: datetime) -> str:
    return timestamp.astimezone(LOCAL_TZ).isoformat(timespec="seconds")


def fmt_utc(timestamp: datetime) -> str:
    return timestamp.astimezone(timezone.utc).isoformat(timespec="seconds")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_schedule_time(value: str) -> datetime:
    """Parse a schedule timestamp.

    If the timestamp has no UTC offset, interpret it using --tz.
    Return the result in UTC for scheduling and comparisons.
    """
    timestamp = datetime.fromisoformat(value.strip())

    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=LOCAL_TZ)

    return timestamp.astimezone(timezone.utc)


# --- schedule / session data types ------------------------------------------


class ScheduleEntry(typing.TypedDict):
    schedule_idx: int  # schedule csv row idx
    satellite: str
    start_time: str
    end_time: str
    frequency: str
    band: str


@dataclass(slots=True)
class TxSession:
    mode: TxMode
    frequency: str
    started_at: datetime
    process: subprocess.Popen | None = None
    schedule_entry: ScheduleEntry | None = None


@dataclass(slots=True)
class ScheduledPass:
    entry: ScheduleEntry
    start_time: datetime
    end_time: datetime
    tx_start: datetime
    location_tag: str
    gap: str


schedule_csv_fields = [
    "satellite",
    "start_time",
    "end_time",
    "frequency",
    "band",
    "location_tag",
    "gap",
]
schedule_fields = ["schedule_idx"] + schedule_csv_fields
event_log_fields = ["runner_id", "event", "timestamp"] + schedule_fields


class TxRunner:
    def __init__(
        self,
        runner_id: str,
        *,
        tx_cmd: str,
        main_event_file: typing.TextIO,
        manual_event_file: typing.TextIO,
        schedule_file: typing.TextIO | None = None,
        lead_sec: float = 0.0,
        early_stop_sec: float = 0.0,
        resume_idx: int = 0,
        precedence: str = "manual",
        logger: logging.Logger = logging.getLogger("runner"),
    ):
        self.runner_id = runner_id
        self.tx_cmd = tx_cmd
        self.logger = logger
        self.precedence = precedence

        # Single source of truth for the current TX lifecycle. `state` drives
        # all gating decisions; `tx` is the session object while a process is
        # running or being torn down, and None once fully idle.
        self.state: TxState = "idle"
        self.tx: TxSession | None = None
        self.session_lock = threading.Lock()
        self.log_lock = threading.RLock()

        # Signalled to interrupt any in-progress waits and shut everything down.
        self.shutdown_event = threading.Event()
        self.schedule_complete_event = threading.Event()
        self.lead_sec = lead_sec
        self.early_stop_sec = early_stop_sec
        self.resume_idx = resume_idx
        self.stop_timeout = 3.0

        self.schedule_file = schedule_file
        # Read schedule CSV using its header row. Input files are expected to
        # provide column names like dummy.csv does.
        self.schedule = (
            csv.DictReader(schedule_file) if schedule_file is not None else None
        )

        self.main_evf = main_event_file
        self.manual_evf = manual_event_file
        self.main_events = self._make_event_writer(main_event_file)
        self.manual_events = self._make_event_writer(manual_event_file)

    def start_tx(
        self,
        schedule_entry: ScheduleEntry | None = None,
        manual_freq: str | None = None,
    ) -> TxSession:
        if schedule_entry is not None:
            mode = "main"
            tx_freq = schedule_entry["frequency"]
        elif manual_freq is not None:
            mode = "manual"
            tx_freq = manual_freq
        else:
            raise ValueError("No frequency provided")
        tx_cmd = [*shlex.split(self.tx_cmd), "-f", tx_freq]

        with self.session_lock:
            if self.state != "idle":
                raise RuntimeError("TX is already running")

            process = subprocess.Popen(
                tx_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )

            session = TxSession(
                mode=mode,
                frequency=tx_freq,
                started_at=utcnow(),
                process=process,
                schedule_entry=schedule_entry,
            )
            self.tx = session
            self.state = "running"

        threading.Thread(
            target=self._stream_output, args=(session,), daemon=True
        ).start()
        threading.Thread(
            target=self._monitor_process, args=(session,), daemon=True
        ).start()

        self.log(
            mode,
            "tx_start",
            schedule_entry=schedule_entry,
            frequency=tx_freq,
            pid=session.process.pid if session.process is not None else None,
            command=" ".join(shlex.quote(arg) for arg in tx_cmd),
        )
        return session

    def stop_tx(self, *, reason: StopReason) -> None:
        with self.session_lock:
            session = self.tx
            if self.state == "stopping":
                raise RuntimeError("TX is already stopping")
            if session is None or self.state != "running":
                raise RuntimeError("TX is not running")

            self.state = "stopping"

        try:
            exit_code = self._terminate_process(session.process)
        finally:
            with self.session_lock:
                if self.tx is session:
                    self.tx = None
                    self.state = "idle"

        stop_time = utcnow()
        duration_sec = max(0, int((stop_time - session.started_at).total_seconds()))
        self.log(
            session.mode,
            f"tx_stop_{reason}",
            schedule_entry=session.schedule_entry,
            frequency=session.frequency,
            exit_code=exit_code,
            duration_sec=duration_sec,
            stop_time=fmt_local(stop_time),
        )

    def _terminate_process(self, process: subprocess.Popen | None) -> int | None:
        """Gracefully terminate a process, force-killing it if it doesn't exit in time."""
        if process is None:
            return None

        if process.poll() is not None:
            return process.returncode

        process.terminate()
        try:
            return process.wait(timeout=self.stop_timeout)
        except subprocess.TimeoutExpired:
            self.logger.warning(
                "TX process %s did not exit within %.1fs; force killing",
                process.pid,
                self.stop_timeout,
            )
            process.kill()
            return process.wait()

    def _monitor_process(self, session: TxSession) -> None:
        """Detect a TX process exiting on its own, without stop_tx() being called."""
        process = session.process
        if process is None:
            return

        exit_code = process.wait()

        with self.session_lock:
            if self.state != "running" or self.tx is not session:
                # Already stopped through stop_tx(), nothing to do.
                return
            self.tx = None
            self.state = "idle"

        stop_time = utcnow()
        duration_sec = max(0, int((stop_time - session.started_at).total_seconds()))
        self.log(
            session.mode,
            "tx_died",
            schedule_entry=session.schedule_entry,
            frequency=session.frequency,
            exit_code=exit_code,
            duration_sec=duration_sec,
            stop_time=fmt_local(stop_time),
        )

    def _log_process_output(self, line: str) -> None:
        normalized = line if line.endswith("\n") else line + "\n"
        for handler in self.logger.handlers:
            if not isinstance(handler, logging.FileHandler):
                continue
            handler.acquire()
            try:
                if handler.stream is None:
                    continue
                handler.stream.write(normalized)
                handler.flush()
            finally:
                handler.release()

    def _stream_output(self, session: TxSession) -> None:
        """Stream TX process stdout/stderr to the console and runner log file."""
        process = session.process
        if process is None or process.stdout is None:
            return

        with suppress(ValueError):
            for line in process.stdout:
                with self.log_lock:
                    print(line, end="" if line.endswith("\n") else "\n", flush=True)
                    self._log_process_output(line)

    def _wait_until(
        self, target: datetime, *, session: TxSession | None = None
    ) -> bool:
        """Wait until `target` time is reached.

        Returns True if `target` was reached normally. Returns False if
        shutdown was requested, or if `session` is no longer the active TX
        session (e.g. it was stopped manually or died early).
        """
        while not self.shutdown_event.is_set():
            if session is not None:
                with self.session_lock:
                    if self.tx is not session:
                        return False

            remaining = (target - utcnow()).total_seconds()
            if remaining <= 0:
                return True

            self.shutdown_event.wait(timeout=min(remaining, 0.5))

        return False

    def _countdown_mark(self, remaining_sec: int) -> int | None:
        """Return the remaining-seconds mark to announce, if any.

        Countdown cadence:
        - every minute while more than 60s remain
        - every 10 seconds from 60s down to 10s
        - every second from 10s down to 1s
        """
        if remaining_sec <= 0:
            return None
        if remaining_sec <= 10:
            return remaining_sec
        if remaining_sec <= 60 and remaining_sec % 10 == 0:
            return remaining_sec
        if remaining_sec > 60 and remaining_sec % 60 == 0:
            return remaining_sec
        return None

    def _format_countdown(self, remaining_sec: int) -> str:
        if remaining_sec >= 3600:
            hours = remaining_sec // 3600
            minutes = (remaining_sec % 3600) // 60
            hours_unit = "hour" if hours == 1 else "hours"
            minutes_unit = "minute" if minutes == 1 else "minutes"
            if minutes == 0:
                return f"{hours} {hours_unit}"
            return f"{hours} {hours_unit} {minutes} {minutes_unit}"
        if remaining_sec % 60 == 0 and remaining_sec >= 60:
            minutes = remaining_sec // 60
            unit = "minute" if minutes == 1 else "minutes"
            return f"{minutes} {unit}"

        unit = "second" if remaining_sec == 1 else "seconds"
        return f"{remaining_sec} {unit}"

    def _wait_until_pass_start(self, scheduled_pass: ScheduledPass) -> bool:
        """Wait for a scheduled TX start while printing countdown updates."""
        announced_marks: set[int] = set()
        target = scheduled_pass.tx_start
        countdown_printed = False

        try:
            while not self.shutdown_event.is_set():
                remaining = (target - utcnow()).total_seconds()
                if remaining <= 0:
                    return True

                remaining_sec = max(1, math.ceil(remaining))
                mark = self._countdown_mark(remaining_sec)

                # Announce the countdown as soon as a pass is pending, even if the
                # current remaining seconds don't line up with a cadence mark.
                if not countdown_printed:
                    mark = remaining_sec

                if mark is not None and mark not in announced_marks:
                    announced_marks.add(mark)
                    with self.log_lock:
                        # \033[K clears the terminal line from cursor to end, preventing trailing characters
                        print(
                            f"\r\033[KTransmitting in {self._format_countdown(remaining_sec)}...",
                            end="",
                            flush=True,
                        )
                    countdown_printed = True

                self.shutdown_event.wait(timeout=min(remaining, 0.5))

            # Shutdown event was set
            return False

        finally:
            # This guarantees cleanup happens on Success, Shutdown, or Exception
            if countdown_printed:
                with self.log_lock:
                    print(flush=True)

    def _load_schedule_passes(self) -> list[ScheduledPass]:
        if self.schedule is None:
            return []

        if self.schedule.fieldnames is None:
            raise ValueError("Schedule CSV is missing a header row")

        missing = [
            field
            for field in schedule_csv_fields
            if field not in self.schedule.fieldnames
        ]
        if missing:
            raise ValueError(f"Schedule CSV missing required columns: {missing}")

        schedule_passes: list[ScheduledPass] = []
        for schedule_idx, row in enumerate(self.schedule):
            entry: ScheduleEntry = {
                "schedule_idx": schedule_idx,
                "satellite": row["satellite"],
                "start_time": row["start_time"],
                "end_time": row["end_time"],
                "frequency": row["frequency"],
                "band": row["band"],
            }

            try:
                start_time = parse_schedule_time(entry["start_time"])
            except ValueError as exc:
                raise ValueError(
                    f"Schedule row {schedule_idx} field 'start_time' is invalid: {exc}"
                ) from exc

            try:
                end_time = parse_schedule_time(entry["end_time"])
            except ValueError as exc:
                raise ValueError(
                    f"Schedule row {schedule_idx} field 'end_time' is invalid: {exc}"
                ) from exc

            if end_time < start_time:
                raise ValueError(
                    f"Schedule row {schedule_idx} field 'end_time' is invalid: must be greater than or equal to 'start_time'"
                )

            schedule_passes.append(
                ScheduledPass(
                    entry=entry,
                    start_time=start_time,
                    end_time=end_time,
                    tx_start=start_time - timedelta(seconds=self.lead_sec),
                    location_tag=row["location_tag"],
                    gap=row["gap"],
                )
            )

        return schedule_passes

    def _should_early_stop(
        self, scheduled_pass: ScheduledPass, next_pass: ScheduledPass | None
    ) -> bool:
        """
        Returns True if the scheduled pass should be early stopped
        (i.e. the gap between the scheduled pass and the next pass is
            within the early stop threshold).
        """

        if next_pass is None or self.early_stop_sec <= 0:
            return False

        gap_sec = (next_pass.start_time - scheduled_pass.end_time).total_seconds()
        return (
            gap_sec <= self.early_stop_sec
            and next_pass.tx_start < scheduled_pass.end_time
        )

    def _preempt_manual_tx(self, entry: ScheduleEntry) -> None:
        with self.session_lock:
            session = self.tx

        if session is None or session.mode != "manual":
            return

        self.logger.warning(
            "Scheduled pass %s is starting; stopping manual TX at %s Hz",
            entry["satellite"],
            session.frequency,
        )

        self.log(
            "main",
            "schedule_preempt_manual",
            schedule_entry=entry,
            manual_frequency=session.frequency,
            scheduled_frequency=entry["frequency"],
        )

        with suppress(RuntimeError):
            self.stop_tx(reason="schedule_preempt")


    def run_schedule(self):
        if self.schedule is None:
            return

        schedule_passes = self._load_schedule_passes()

        for idx, scheduled_pass in enumerate(schedule_passes):
            if self.shutdown_event.is_set():
                break

            entry = scheduled_pass.entry
            schedule_idx = entry["schedule_idx"]
            if schedule_idx < self.resume_idx:
                continue

            next_pass = (
                schedule_passes[idx + 1] if idx + 1 < len(schedule_passes) else None
            )
            effective_end = scheduled_pass.end_time
            is_preempted = self._should_early_stop(scheduled_pass, next_pass)
            if is_preempted and next_pass is not None:
                effective_end = next_pass.tx_start

            if effective_end <= utcnow():
                event = (
                    "schedule_skip_preempt"
                    if effective_end < scheduled_pass.end_time
                    else "schedule_skip_expired"
                )
                self.log(
                    "main",
                    event,
                    schedule_entry=entry,
                    satellite=entry["satellite"],
                    schedule_idx=schedule_idx,
                    effective_end=fmt_local(effective_end),
                )
                continue

            self.log(
                "main",
                "schedule_pending",
                schedule_entry=entry,
                satellite=entry["satellite"],
                schedule_idx=schedule_idx,
                tx_start=fmt_local(scheduled_pass.tx_start),
                start_time=fmt_local(scheduled_pass.start_time),
                end_time=fmt_local(scheduled_pass.end_time),
                gap=scheduled_pass.gap,
            )
            if is_preempted and next_pass is not None:
                self.log(
                    "main",
                    "schedule_preempt",
                    schedule_entry=entry,
                    satellite=next_pass.entry["satellite"],
                    effective_end=fmt_local(effective_end),
                )

            if not self._wait_until_pass_start(scheduled_pass):
                break
            if self.precedence == "schedule": # default == manual, then manual takes precedence
                # warn, log, and stop manual TX if manual running when scheduled pass is about to start
                self._preempt_manual_tx(entry)
            with self.session_lock:
                active_session = self.tx

            if active_session is not None:
                reached_end_while_busy = self._wait_until(
                    effective_end, session=active_session
                )
                if self.shutdown_event.is_set():
                    break

                with self.session_lock:
                    still_busy = self.state != "idle"

                if still_busy or reached_end_while_busy or effective_end <= utcnow():
                    self.log("main", "schedule_skip_busy", schedule_entry=entry)
                    continue

            try:
                session = self.start_tx(schedule_entry=entry)
            except RuntimeError as exc:
                self.logger.warning("Could not start scheduled TX: %s", exc)
                continue

            reached_target = self._wait_until(effective_end, session=session)

            with self.session_lock:
                still_active = self.state == "running" and self.tx is session

            if still_active:
                with suppress(RuntimeError):
                    self.stop_tx(reason="schedule")

            if not reached_target and self.shutdown_event.is_set():
                break

        # print schedule is done -> can still do manual TX commands, but no more scheduled passes
        if not self.shutdown_event.is_set():
            self.schedule_complete_event.set()
            self.log(
                "main",
                "schedule_complete",
                total_passes=len(schedule_passes),
            )

            with self.log_lock:
                print(
                    "Schedule complete. No scheduled passes remain; "
                    "manual TX commands are still available.",
                    flush=True,
                )
    def _run_schedule_safe(self) -> None:
        try:
            self.run_schedule()
        except Exception as exc:
            self.logger.exception("Schedule thread failed")
            self.log(
                "main",
                "schedule_error",
                level=logging.ERROR,
                error=str(exc),
            )
            self.shutdown_event.set()

    def _handle_signal(self, signum, _frame) -> None:
        self.logger.info("Received signal %s, shutting down", signum)
        self.shutdown_event.set()
        raise KeyboardInterrupt()

    def run_main(self, *, cmdline: bool = False):
        self.log(
            "main",
            event="runner_start",
            id=self.runner_id,
            schedule=str(self.schedule_file.name) if self.schedule_file else None,
            tx_cmd=self.tx_cmd,
            lead_sec=self.lead_sec,
            early_stop_sec=self.early_stop_sec,
            resume_idx=self.resume_idx,
            main_events=getattr(self.main_evf, "name", None),
            manual_events=getattr(self.manual_evf, "name", None),
            log_file=self._log_file_path(),
        )

        signal.signal(signal.SIGINT, self._handle_signal)
        signal.signal(signal.SIGTERM, self._handle_signal)

        sched_thread = threading.Thread(target=self._run_schedule_safe, daemon=True)
        sched_thread.start()

        try:
            if cmdline:
                TxRunnerShell(self).cmdloop()
            else:
                while sched_thread.is_alive():
                    sched_thread.join(timeout=0.5)
        except KeyboardInterrupt:
            print()
        finally:
            self.shutdown_event.set()
            with suppress(RuntimeError):
                self.stop_tx(reason="runner_stop")
            sched_thread.join(timeout=self.stop_timeout + 5)
            self.log(
                "main",
                event="runner_stop",
                id=self.runner_id,
                main_events=getattr(self.main_evf, "name", None),
                manual_events=getattr(self.manual_evf, "name", None),
                log_file=self._log_file_path(),
            )
            self.main_evf.close()
            self.manual_evf.close()
            if self.schedule_file is not None:
                self.schedule_file.close()

    def log(
        self,
        log_mode: TxMode,
        event: str,
        *,
        schedule_entry: ScheduleEntry | None = None,
        frequency: str | None = None,
        level: int = logging.INFO,
        **kwargs,
    ):
        with self.log_lock:
            timestamp = utcnow()
            event_log = self.main_events if log_mode == "main" else self.manual_events
            event_file = self.main_evf if log_mode == "main" else self.manual_evf

            event_row: dict[str, typing.Any] = {
                field: ""
                for field in event_log_fields
                if field not in {"runner_id", "event", "timestamp"}
            }
            if schedule_entry is not None:
                for key, value in schedule_entry.items():
                    if key in {"start_time", "end_time"} and isinstance(value, str):
                        with suppress(ValueError):
                            value = fmt_local(parse_schedule_time(value))
                    event_row[key] = value
            if frequency is not None:
                event_row["frequency"] = frequency

            context = " ".join(
                f"{key}={value!r}"
                for key, value in kwargs.items()
                if value not in (None, "")
            )
            message = event if not context else f"{event} {context}"
            self.logger.log(level, message)

            event_log.writerow(
                {
                    "runner_id": self.runner_id,
                    "event": event,
                    "timestamp": fmt_local(timestamp),
                    **event_row,
                }
            )
            event_file.flush()

    def _make_event_writer(self, file: typing.TextIO) -> csv.DictWriter:
        writer = csv.DictWriter(file, fieldnames=event_log_fields)
        writer.writeheader()
        return writer

    def _log_file_path(self) -> str | None:
        for handler in self.logger.handlers:
            if isinstance(handler, logging.FileHandler):
                return handler.baseFilename
        return None


class TxRunnerShell(Cmd):
    prompt = "tx-runner> "

    def __init__(self, runner: TxRunner):
        super().__init__()
        self.runner = runner

    def do_start(self, freq: str):
        if not freq:
            print("Usage: start [freq]")
            return

        try:
            if float(freq) < 1e6:
                print("Please use 10e6 syntax (not 10 or 10MHz)")
                return
        except ValueError:
            print(
                "Invalid frequency. Please specify frequency in hertz (10e6 or 10000000.0)."
            )
            return

        try:
            self.runner.start_tx(manual_freq=freq)
        except RuntimeError as exc:
            print(exc)

    def do_stop(self, _):
        try:
            self.runner.stop_tx(reason="manual")
        except RuntimeError as exc:
            print(exc)

    def do_status(self, _):
        with self.runner.session_lock:
            state = self.runner.state
            session = self.runner.tx
        if self.runner.schedule_complete_event.is_set():
            print("Schedule:   complete — manual mode only")
        else:
            print("Schedule:   active or pending")
        if (
            state != "idle"
            and session is not None
            and session.process is not None
            and session.process.poll() is None
        ):
            print(f"TX is {state} with PID {session.process.pid}")
            if session.schedule_entry is not None:
                print(f"Satellite:     {session.schedule_entry['satellite']}")
                print(f"Band:          {session.schedule_entry['band']}")
                until = parse_schedule_time(session.schedule_entry['end_time'])
                print(f"TX until local: {fmt_local(until)}")
                print(f"TX until UTC:   {fmt_utc(until)}")
            else:
                print("Satellite:     manual")
                print("Band:          manual")
            print(f"Frequency:     {session.frequency}")
            print(f"Started local: {fmt_local(session.started_at)}")
            print(f"Started UTC:   {fmt_utc(session.started_at)}")
        else:
            print("TX is not running.")

        print(f"Runner ID: {self.runner.runner_id}")
        log_file = self.runner._log_file_path()
        if log_file is not None:
            print(f"Log file:  {log_file}")
        print(f"Main CSV:  {self.runner.main_evf.name}")
        print(f"Manual CSV: {self.runner.manual_evf.name}")

    def emptyline(self):
        return False

    def do_quit(self, _):
        """Stop and exit the runner"""
        print("Bye")
        return True

    do_exit = do_quit
    do_EOF = do_quit


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--tx-cmd", type=str, required=True)
    parser.add_argument("--schedule-csv", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("logs"))
    parser.add_argument(
        "--lead-sec",
        type=float,
        default=0.0,
        help="Start TX this many seconds before start_time.",
    )
    parser.add_argument(
        "--early-stop-sec",
        type=float,
        default=0.0,
        help=(
            "If the next pass starts within this many seconds of the current pass end, "
            "allow the current scheduled pass to stop at the next lead-adjusted start."
        ),
    )
    parser.add_argument(
        "--resume-idx",
        type=int,
        default=0,
        help="Resume from this CSV row index.",
    )

    parser.add_argument(
        "--tz",
        type=str,
        default="America/Chicago",
        help="Timezone for logging.",
    )

    parser.add_argument(
        "--precedence",
        type=str,
        default="manual",
        help="Precedence for handling overlapping sessions.",
    )

    args = parser.parse_args()
    LOCAL_TZ = ZoneInfo(args.tz)
    output_dir: Path = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    runner_start = utcnow()
    runner_id = runner_start.strftime("%Y%m%dT%H%M%SZ")
    logging.basicConfig(
        level=logging.DEBUG,
        handlers=[
            logging.FileHandler(output_dir / f"tx_{runner_id}.log", mode="x"),
            logging.StreamHandler(),
        ],
        format="[%(asctime)s] %(levelname)-7s %(message)s",
    )

    if runner_start.year < 2026:
        logging.warning("Runner started before 2026. Is system time correct?")
        print("Continuing in 5 seconds...")
        sleep(5)

    runner = TxRunner(
        runner_id,
        tx_cmd=args.tx_cmd,
        schedule_file=open(args.schedule_csv, mode="r") if args.schedule_csv else None,
        main_event_file=open(output_dir / f"tx_{runner_id}.csv", mode="x"),
        manual_event_file=open(output_dir / f"tx_{runner_id}_manual.csv", mode="x"),
        lead_sec=args.lead_sec,
        early_stop_sec=args.early_stop_sec,
        resume_idx=args.resume_idx, precedence=args.precedence
    )

    runner.run_main(cmdline=True)
