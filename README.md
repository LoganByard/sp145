# sp145

A small Python wrapper around the Signal Hound SP145 device API. This API provides more usable and straight forward methods for recording and streaming IQ data. This also serves as a good example for interacting with the raw SP145 device api for future development.

## Contents

- `sp.py` — the `sp` class, a thin, higher-level wrapper around the raw
  device API for opening the device, configuring IQ streaming, and
  recording IQ captures to disk.
- `test_sp.py` — an extensive integration test. It requires a
  SP145 to be connected.
- `spdevice/` — Python bindings (`sp_api.py`) and the compiled shared
  library for the Signal Hound SP API. Taken from the SignalHound SDK and modified, details later.
- `signal_hound_sdk/` — the vendor SDK. Not maintained here; see
  [Signal Hound](https://signalhound.com/) for the official SDK and
  documentation.

## Requirements

- An SP145 connected via USB.
- Python 3 with `numpy` installed.

## Setup
Download the API from GitHub.

```
git clone https://github.com/LoganByard/sp145.git
```

**Note:** this API includes the SignalHound SDK. For full documentation on the SDK please visit [Signal Hound](https://signalhound.com/).

It is recommended to test the api before 
using. Make sure a SP145 device is connected to your computer before testing. Run the tests with the following command: 

```python
python test_sp.py
```

**Important:** In order for `spdevice/sp_api.py` to work, important changes were made to the `SpStatus` enum and the method `error_check()`. If you intend to use the SignalHound SDK's python API, you will need to make these changes. To see an unmodified version of the SDk API, please see `signal_hound_sdk/device_apis/sp_series/examples/python/spdevice/sp_api.py`.

**Note:** This repository provides you a functional implementation as is.

## Basic Usage

The basic pattern is: open the device, record/stream IQ, close device.

This example will save 1 second of IQ data to `capture.iq`:

```python
from sp import sp

analyzer = sp()
analyzer.open()

analyzer.record_iq(duration=1.0, save_file="capture.iq")

analyzer.close()
```

This example streams 1 second of IQ data:

```python
from sp import sp

analyzer = sp()
analyzer.open()

for iq_buf in analyzer.stream_iq(duration=1.0):
    print(size(iq_buf))  # process IQ data here

analyzer.close()
```

Omit `duration` to stream indefinitely, and stop whenever you like:

```python
for i, iq_buf in enumerate(analyzer.stream_iq()):
    print(size(iq_buf)) # process IQ data here
    if i >= 100:
        break
```

Individual settings can also be changed directly:

```python
analyzer.set_iq_center_frequency(2.45e9)
analyzer.set_ref_level(-30)
analyzer.set_iq_bandwidth(20e6)
```

**Important:** The SignalHound SDK device API is NOT thread safe. It is not recommended to use this API while any other instance of this API, the SDK, or Spike exist.

## Method Summary

| Method | Description |
| --- | --- |
| `open()` | Opens the device, prints device info, and sets the mode to IQ streaming. Must be called before any other method. |
| `get_device_info(verbose=False, print_info=True)` | Returns a dict with device handle, serial number, firmware version, and diagnostics. Prints a summary unless `print_info=False`; includes diagnostics when `verbose=True`. |
| `record_iq(duration, save_file="default_recording.iq", center_frequency=None, sample_rate=None, bandwidth=None, data_type=None, iq_buf_size=None, ref_level=None)` | Configures the device, records IQ data for `duration` seconds, and writes it to `save_file`. Any setting left as `None` falls back to the analyzer's current value. Values set to defaults when `open()` is called. |
| `stream_iq(duration=None, center_frequency=None, sample_rate=None, bandwidth=None, data_type=None, iq_buf_size=None, ref_level=None)` | Configures the device immediately and returns a generator that yields IQ buffers one at a time. If `duration` is `None`, streams indefinitely until the caller stops iterating. |
| `set_mode(mode: SpMode)` | Sets the device operating mode (e.g. `SpMode.spModeIQStreaming`). |
| `set_ref_level(ref_level: int)` | Sets the reference level in dBm. Valid range is -130 to 20. |
| `set_iq_data_type(data_type: SpDataType)` | Sets the IQ sample data type. Valid data types are: `SpDataType.spDataType32fc` and `SpDataType.spDataType16sc` |
| `set_iq_center_frequency(freq: float)` | Sets the IQ center frequency in Hz. Valid range is 100 kHz to 14.5 GHz. |
| `set_iq_sample_rate(sample_rate: float)` | Sets the IQ sample rate in Hz. Must be one of the supported rates: 61.44e6, 30.72e6, 15.36e6, 7.68e6, 3.84e6, 1.92e6, 960e3, 480e3, 240e3, 120e3, 60e3, 30e3. |
| `set_iq_bandwidth(bandwidth: float)` | Sets the IQ bandwidth in Hz. Valid range is 1 kHz to 41.5 MHz. |
| `get_config()` | Returns a dict of the analyzer's current configuration: ref level, data type, center frequency, sample rate, bandwidth, and mode. |
| `close()` | Closes the device handle. Always call this when done. |