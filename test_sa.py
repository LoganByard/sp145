from sa import sa
from spdevice.sp_api import SpMode, SpDataType
import os
import traceback


def run_test(name, func):
    print("\n" + "=" * 70)
    print(f"TEST: {name}")
    print("=" * 70)

    try:
        func()
        print(f"✓ PASSED: {name}")
    except Exception as e:
        print(f"✗ FAILED: {name}")
        print(e)
        traceback.print_exc()


def main():
    analyzer = sa()

    try:
        run_test("Open Device", analyzer.open)

        def device_info():
            info = analyzer.get_device_info(verbose=True)
            print(info)

        run_test("Get Device Info", device_info)

        def print_config():
            config = analyzer.get_config()
            print(config)

        run_test("Print Current Configuration", print_config)

        def setters():
            analyzer.set_ref_level(-30)
            analyzer.set_iq_center_frequency(2.45e9)
            analyzer.set_iq_sample_rate(30.72e6)
            analyzer.set_iq_bandwidth(20e6)
            analyzer.set_iq_data_type(SpDataType.spDataType32fc)
            analyzer.set_mode(SpMode.spModeIQStreaming)

        run_test("Configuration Setters", setters)

        def invalid_ref():
            try:
                analyzer.set_ref_level(100)
                raise RuntimeError("Expected ValueError")
            except ValueError:
                print("Caught expected ValueError")

        run_test("Invalid Reference Level", invalid_ref)

        def invalid_freq():
            try:
                analyzer.set_iq_center_frequency(20e9)
                raise RuntimeError("Expected ValueError")
            except ValueError:
                print("Caught expected ValueError")

        run_test("Invalid Center Frequency", invalid_freq)

        def invalid_bw():
            try:
                analyzer.set_iq_bandwidth(100e6)
                raise RuntimeError("Expected ValueError")
            except ValueError:
                print("Caught expected ValueError")

        run_test("Invalid Bandwidth", invalid_bw)

        def invalid_sample_rate():
            try:
                analyzer.set_iq_sample_rate(123456)
                raise RuntimeError("Expected ValueError")
            except ValueError:
                print("Caught expected ValueError")

        run_test("Invalid Sample Rate", invalid_sample_rate)

        def record():
            filename = "test_recording.iq"

            if os.path.exists(filename):
                os.remove(filename)

            analyzer.record_iq(
                duration=1.0,
                save_file=filename
            )

            if not os.path.exists(filename):
                raise RuntimeError("Recording file not created")

            size = os.path.getsize(filename)

            if size == 0:
                raise RuntimeError("Recording file is empty")

            print(f"Recording size: {size:,} bytes")

        run_test("Record 1 Second IQ", record)

        def final_config():
            print(analyzer.get_config())

        run_test("Final Configuration", final_config)

    finally:
        print("\n" + "=" * 70)
        print("Closing Device")
        print("=" * 70)
        analyzer.close()


if __name__ == "__main__":
    main()