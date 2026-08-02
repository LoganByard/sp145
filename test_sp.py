"""
Hardware integration test for sp.py.

This test requires a real SP145 device to be connected to the machine —
it is not a mocked/unit test suite. It exercises the sp class end to end:
opening the device, reading info, configuring IQ streaming, validating
guard rails on bad input, recording IQ data, and closing/reopening the
device.

Run with:
    python test_sp.py
or:
    make test
"""
import os
import traceback

from sp import sp
from spdevice.sp_api import SpMode, SpDataType

RESULTS = []


def run_test(name, func):
    print("\n" + "=" * 70)
    print(f"TEST: {name}")
    print("=" * 70)

    try:
        func()
        print(f"PASSED: {name}")
        RESULTS.append((name, True, None))
    except Exception as e:
        print(f"FAILED: {name}")
        print(e)
        traceback.print_exc()
        RESULTS.append((name, False, str(e)))


def expect_raises(exc_type, func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except exc_type:
        return
    except Exception as e:
        raise AssertionError(f"Expected {exc_type.__name__}, got {type(e).__name__}: {e}")
    raise AssertionError(f"Expected {exc_type.__name__}, but no exception was raised")


def cleanup_file(path):
    if os.path.exists(path):
        os.remove(path)


def expected_file_size(duration, sample_rate, iq_buf_size, bytes_per_sample=8):
    num_captures = int(duration * sample_rate / iq_buf_size)
    return num_captures * iq_buf_size * bytes_per_sample


def main():
    analyzer = sp()

    # --- Guard rails before the device is open ---

    def unopened_get_info():
        expect_raises(RuntimeError, analyzer.get_device_info)

    run_test("Methods Raise Before Open", unopened_get_info)

    def unopened_record():
        expect_raises(RuntimeError, analyzer.record_iq, 0.1)

    run_test("Record Raises Before Open", unopened_record)

    def unopened_stream():
        expect_raises(RuntimeError, analyzer.stream_iq, 0.1)

    run_test("Stream Raises Before Open", unopened_stream)

    def unopened_setters():
        expect_raises(RuntimeError, analyzer.set_ref_level, -30)
        expect_raises(RuntimeError, analyzer.set_iq_center_frequency, 2.45e9)
        expect_raises(RuntimeError, analyzer.set_iq_sample_rate, 30.72e6)
        expect_raises(RuntimeError, analyzer.set_iq_bandwidth, 20e6)
        expect_raises(RuntimeError, analyzer.set_iq_data_type, SpDataType.spDataType32fc)
        expect_raises(RuntimeError, analyzer.set_mode, SpMode.spModeIQStreaming)

    run_test("Setters Raise Before Open", unopened_setters)

    try:
        # --- Basic lifecycle ---

        run_test("Open Device", analyzer.open)

        def device_info():
            info = analyzer.get_device_info(verbose=True)
            assert info["device_handle"] is not None
            assert info["serial_number"] is not None
            assert info["firmware"] is not None
            print(info)

        run_test("Get Device Info", device_info)

        def print_config():
            config = analyzer.get_config()
            assert config["mode"] == SpMode.spModeIQStreaming
            print(config)

        run_test("Print Current Configuration", print_config)

        # --- Setters: valid values ---

        def valid_ref_levels():
            for level in [-130, -50, -20, 0, 20]:
                analyzer.set_ref_level(level)
                assert analyzer.ref_level == level

        run_test("Set Valid Reference Levels", valid_ref_levels)

        def valid_center_freqs():
            for freq in [100e3, 2.4e9, 5.8e9, 14.5e9]:
                analyzer.set_iq_center_frequency(freq)
                assert analyzer.center_frequency == freq

        run_test("Set Valid Center Frequencies", valid_center_freqs)

        def valid_sample_rates():
            for rate in [61.44e6, 30.72e6, 15.36e6, 7.68e6, 3.84e6,
                         1.92e6, 960e3, 480e3, 240e3, 120e3, 60e3, 30e3]:
                analyzer.set_iq_sample_rate(rate)
                assert analyzer.sample_rate == rate

        run_test("Set Valid Sample Rates", valid_sample_rates)

        def valid_bandwidths():
            for bw in [1e3, 1e6, 20e6, 41.5e6]:
                analyzer.set_iq_bandwidth(bw)
                assert analyzer.bandwidth == bw

        run_test("Set Valid Bandwidths", valid_bandwidths)

        def valid_data_types():
            for dt in [SpDataType.spDataType32fc, SpDataType.spDataType16sc]:
                analyzer.set_iq_data_type(dt)
                assert analyzer.data_type == dt
            analyzer.set_iq_data_type(SpDataType.spDataType32fc)

        run_test("Set Valid IQ Data Types", valid_data_types)

        def valid_mode():
            analyzer.set_mode(SpMode.spModeIQStreaming)
            assert analyzer.mode == SpMode.spModeIQStreaming

        run_test("Set Valid Mode", valid_mode)

        # --- Setters: invalid values ---

        def invalid_ref():
            expect_raises(ValueError, analyzer.set_ref_level, 100)
            expect_raises(ValueError, analyzer.set_ref_level, -200)

        run_test("Invalid Reference Level", invalid_ref)

        def invalid_freq():
            expect_raises(ValueError, analyzer.set_iq_center_frequency, 20e9)
            expect_raises(ValueError, analyzer.set_iq_center_frequency, 1)

        run_test("Invalid Center Frequency", invalid_freq)

        def invalid_bw():
            expect_raises(ValueError, analyzer.set_iq_bandwidth, 100e6)
            expect_raises(ValueError, analyzer.set_iq_bandwidth, 1)

        run_test("Invalid Bandwidth", invalid_bw)

        def invalid_sample_rate():
            expect_raises(ValueError, analyzer.set_iq_sample_rate, 123456)

        run_test("Invalid Sample Rate", invalid_sample_rate)

        def none_values():
            expect_raises(ValueError, analyzer.set_ref_level, None)
            expect_raises(ValueError, analyzer.set_iq_center_frequency, None)
            expect_raises(ValueError, analyzer.set_iq_sample_rate, None)
            expect_raises(ValueError, analyzer.set_iq_bandwidth, None)
            expect_raises(ValueError, analyzer.set_iq_data_type, None)
            expect_raises(ValueError, analyzer.set_mode, None)

        run_test("None Values Rejected", none_values)

        # --- Restore known-good config before recording ---

        def restore_defaults():
            analyzer.set_ref_level(-20)
            analyzer.set_iq_center_frequency(2.4e9)
            analyzer.set_iq_sample_rate(30.72e6)
            analyzer.set_iq_bandwidth(20e6)
            analyzer.set_iq_data_type(SpDataType.spDataType32fc)
            analyzer.set_mode(SpMode.spModeIQStreaming)

        run_test("Restore Default Configuration", restore_defaults)

        # --- Recording ---

        def record_default():
            filename = "test_recording_default.iq"
            cleanup_file(filename)
            try:
                analyzer.record_iq(duration=1.0, save_file=filename)
                assert os.path.exists(filename), "Recording file not created"
                size = os.path.getsize(filename)
                assert size > 0, "Recording file is empty"
                print(f"Recording size: {size:,} bytes")
            finally:
                cleanup_file(filename)

        run_test("Record 1 Second IQ (default settings)", record_default)

        def record_custom():
            filename = "test_recording_custom.iq"
            cleanup_file(filename)
            try:
                duration = 0.5
                sample_rate = 15.36e6
                iq_buf_size = 65536
                analyzer.record_iq(
                    duration=duration,
                    save_file=filename,
                    center_frequency=915e6,
                    sample_rate=sample_rate,
                    bandwidth=10e6,
                    data_type=SpDataType.spDataType32fc,
                    iq_buf_size=iq_buf_size,
                    ref_level=-10,
                )
                assert os.path.exists(filename), "Recording file not created"
                size = os.path.getsize(filename)
                expected = expected_file_size(duration, sample_rate, iq_buf_size)
                print(f"Recording size: {size:,} bytes (expected ~{expected:,})")
                assert size == expected, "Recording size does not match expected size"
            finally:
                cleanup_file(filename)

        run_test("Record IQ With Custom Parameters", record_custom)

        def record_short_burst():
            filename = "test_recording_short.iq"
            cleanup_file(filename)
            try:
                analyzer.record_iq(duration=0.1, save_file=filename)
                assert os.path.exists(filename)
                assert os.path.getsize(filename) > 0
            finally:
                cleanup_file(filename)

        run_test("Record Very Short IQ Burst", record_short_burst)

        def record_multiple_sequential():
            for i in range(3):
                filename = f"test_recording_seq_{i}.iq"
                cleanup_file(filename)
                try:
                    analyzer.record_iq(duration=0.2, save_file=filename)
                    assert os.path.getsize(filename) > 0
                finally:
                    cleanup_file(filename)

        run_test("Record Multiple Sequential IQ Captures", record_multiple_sequential)

        def config_persists_after_recording():
            config = analyzer.get_config()
            assert config["iq_center_frequency"] == 915e6
            print(config)

        run_test("Configuration Persists After Recording", config_persists_after_recording)

        # --- Streaming ---

        def stream_returns_generator():
            import types
            stream = analyzer.stream_iq(duration=0.1)
            assert isinstance(stream, types.GeneratorType)

        run_test("Stream Returns Generator", stream_returns_generator)

        def stream_default():
            count = 0
            for iq_buf in analyzer.stream_iq(duration=0.2):
                assert iq_buf.size == analyzer.iq_buf_size
                count += 1
            expected = int(0.2 * analyzer.sample_rate / analyzer.iq_buf_size)
            assert count == expected, f"Expected {expected} buffers, got {count}"

        run_test("Stream IQ (default settings)", stream_default)

        def stream_custom():
            sample_rate = 15.36e6
            iq_buf_size = 65536
            count = 0
            for iq_buf in analyzer.stream_iq(
                duration=0.5,
                center_frequency=915e6,
                sample_rate=sample_rate,
                bandwidth=10e6,
                data_type=SpDataType.spDataType32fc,
                iq_buf_size=iq_buf_size,
                ref_level=-10,
            ):
                assert iq_buf.size == iq_buf_size
                count += 1
            expected = int(0.5 * sample_rate / iq_buf_size)
            assert count == expected, f"Expected {expected} buffers, got {count}"

        run_test("Stream IQ With Custom Parameters", stream_custom)

        def stream_early_break():
            count = 0
            for iq_buf in analyzer.stream_iq():
                count += 1
                if count >= 5:
                    break
            assert count == 5

        run_test("Stream IQ Indefinitely And Break Early", stream_early_break)

        # --- Reconfigure and record again to make sure state is consistent ---

        def reconfigure_and_record():
            filename = "test_recording_reconfigured.iq"
            cleanup_file(filename)
            try:
                analyzer.set_iq_center_frequency(5.8e9)
                analyzer.set_iq_sample_rate(7.68e6)
                analyzer.set_iq_bandwidth(5e6)
                analyzer.record_iq(duration=0.2, save_file=filename)
                assert os.path.getsize(filename) > 0
                config = analyzer.get_config()
                assert config["iq_center_frequency"] == 5.8e9
                assert config["iq_sample_rate"] == 7.68e6
            finally:
                cleanup_file(filename)

        run_test("Reconfigure Then Record", reconfigure_and_record)

        def final_config():
            print(analyzer.get_config())

        run_test("Final Configuration", final_config)

    finally:
        print("\n" + "=" * 70)
        print("Closing Device")
        print("=" * 70)
        analyzer.close()

    # --- Guard rails after close ---

    def closed_double_close():
        analyzer.close()  # should be a no-op, not raise

    run_test("Double Close Is Safe", closed_double_close)

    def closed_get_info():
        expect_raises(RuntimeError, analyzer.get_device_info)

    run_test("Methods Raise After Close", closed_get_info)

    # --- Reopen to make sure the device can be reused after close ---

    def reopen_device():
        analyzer.open()
        info = analyzer.get_device_info(print_info=True)
        assert info["device_handle"] is not None

    run_test("Reopen Device After Close", reopen_device)

    analyzer.close()

    # --- Summary ---

    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    failed = [name for name, ok, _ in RESULTS if not ok]
    print(f"{passed}/{len(RESULTS)} tests passed")
    if failed:
        print("Failed tests:")
        for name in failed:
            print(f"  - {name}")

    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
