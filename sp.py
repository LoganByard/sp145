from spdevice.sp_api import *
from dataclasses import dataclass

@dataclass(frozen=True)
class DefaultIQSettings:
    IQ_SAMPLE_RATE = 30.72e6
    IQ_BANDWIDTH = 20e6
    IQ_CENTER_FREQUENCY = 2.4e9
    REF_LEVEL = -20
    DATA_TYPE = SpDataType.spDataType32fc
    MODE = SpMode.spModeIQStreaming
    IQ_BUF_SIZE = 262144

class sp:
    def __init__(self):
        self.handle = None
        self.bandwidth = DefaultIQSettings.IQ_BANDWIDTH
        self.center_frequency = DefaultIQSettings.IQ_CENTER_FREQUENCY
        self.sample_rate = DefaultIQSettings.IQ_SAMPLE_RATE
        self.data_type = DefaultIQSettings.DATA_TYPE
        self.ref_level = DefaultIQSettings.REF_LEVEL
        self.mode = DefaultIQSettings.MODE
        self.iq_buf_size = DefaultIQSettings.IQ_BUF_SIZE
    
    def open(self):
        self.handle = sp_open_device()["device"]
        
        print("Device opened")
        self.get_device_info(print_info=True, verbose=False)
        
        self.set_mode(DefaultIQSettings.MODE)
        
    def get_device_info(self, verbose: bool = False, print_info: bool = True):
        if self.handle is None:
            raise RuntimeError("Device handle is not initialized")
        
        diagnostics = sp_get_device_diagnostics(self.handle)
        firmware = sp_get_firmware_version(self.handle)
        ser_num = sp_get_serial_number(self.handle)
        
        if print_info:
            print("Device Information")
            print("__________________")
            print(f"Device Handle: {self.handle}")
            print(f"Serial Number: {ser_num}")
            print(f"Firmware Version: {firmware}")
            if verbose:
                print(f"Device Diagnostics: {diagnostics}")
        
        return {
            "device_handle": self.handle,
            "serial_number": ser_num,
            "firmware": firmware,
            "diagnostics": diagnostics
        }
        
            
    def record_iq(self, duration: float, 
                  save_file: str = "default_recording.iq",
                  center_frequency: int = None, 
                  sample_rate: float = None, 
                  bandwidth: float = None, 
                  data_type: SpDataType = None,
                  iq_buf_size: int = None,
                  ref_level: float = None):
        if self.handle is None:
            raise RuntimeError("Device handle is not initialized")
        
        if center_frequency is None:
            center_frequency = self.center_frequency
        if sample_rate is None:
            sample_rate = self.sample_rate
        if bandwidth is None:
            bandwidth = self.bandwidth
        if data_type is None:
            data_type = self.data_type
        if ref_level is None:
            ref_level = self.ref_level
        if iq_buf_size is None:
            iq_buf_size = self.iq_buf_size

        self.set_ref_level(ref_level)
        self.set_iq_data_type(data_type)
        self.set_iq_center_frequency(center_frequency)
        self.set_iq_sample_rate(sample_rate)
        self.set_iq_bandwidth(bandwidth)
        self.set_mode(SpMode.spModeIQStreaming)
        sp_set_IQ_software_filter(self.handle, False)        
        
        num_captures = int(duration * sample_rate / iq_buf_size)
        with open(save_file, "wb") as f:
            for i in range(num_captures):
                iq_buf = sp_get_IQ(self.handle, iq_buf_size, 0, False)["iq_buf"]
                f.write(iq_buf)
        
        # sp_configure(self.handle, SpMode.spModeIdle) currently not working
        print(f"Recorded IQ data for duration: {duration}s at center frequency: {center_frequency}Hz with sample rate: "
              f"{sample_rate/1e6}MHz and bandwidth: {bandwidth}Hz and data type: {data_type} and reference level: {ref_level}dB")
        print(f"Saved IQ data to file: {save_file}")
            
    def stream_iq(self, duration: float = None,
                  center_frequency: int = None,
                  sample_rate: float = None,
                  bandwidth: float = None,
                  data_type: SpDataType = None,
                  iq_buf_size: int = None,
                  ref_level: float = None):
        if self.handle is None:
            raise RuntimeError("Device handle is not initialized")

        if center_frequency is None:
            center_frequency = self.center_frequency
        if sample_rate is None:
            sample_rate = self.sample_rate
        if bandwidth is None:
            bandwidth = self.bandwidth
        if data_type is None:
            data_type = self.data_type
        if ref_level is None:
            ref_level = self.ref_level
        if iq_buf_size is None:
            iq_buf_size = self.iq_buf_size

        self.set_ref_level(ref_level)
        self.set_iq_data_type(data_type)
        self.set_iq_center_frequency(center_frequency)
        self.set_iq_sample_rate(sample_rate)
        self.set_iq_bandwidth(bandwidth)
        self.set_mode(SpMode.spModeIQStreaming)
        sp_set_IQ_software_filter(self.handle, False)

        print(f"Streaming IQ data at center frequency: {center_frequency}Hz with sample rate: "
              f"{sample_rate/1e6}MHz and bandwidth: {bandwidth}Hz and data type: {data_type} and reference level: {ref_level}dB")

        def generator():
            if duration is None:
                while True:
                    yield sp_get_IQ(self.handle, iq_buf_size, 0, False)["iq_buf"]
            else:
                num_captures = int(duration * sample_rate / iq_buf_size)
                for _ in range(num_captures):
                    yield sp_get_IQ(self.handle, iq_buf_size, 0, False)["iq_buf"]

        return generator()

    def set_mode(self, mode: SpMode):
        if self.handle is None:
            raise RuntimeError("Device handle is not initialized")
        if mode is None:
            raise ValueError(f"Mode cannot be None")
        print(f"Setting device mode to: {mode} ({mode.value})")
        sp_configure(self.handle, mode.value)
        self.mode = mode
    
    def set_ref_level(self, ref_level: int):
        if self.handle is None:
            raise RuntimeError("Device handle is not initialized")
        if ref_level < -130 or ref_level > 20:
            raise ValueError(f"Invalid reference level: {ref_level}\nValid reference levels are between -130 and 20 dBm")
        if ref_level is None:
            raise ValueError(f"Reference level cannot be None")
        
        print(f"Setting reference level to: {ref_level}dBm")
        self.ref_level = ref_level
        sp_set_ref_level(self.handle, ref_level)
    
    def set_iq_data_type(self, data_type: SpDataType):
        if self.handle is None:
            raise RuntimeError("Device handle is not initialized")
        if data_type is None:
            raise ValueError(f"Data type cannot be None")
        
        print(f"Setting IQ data type to: {data_type}")
        self.data_type = data_type
        sp_set_IQ_data_type(self.handle, data_type)
            
    def set_iq_center_frequency(self, freq: float):
        if self.handle is None:
            raise RuntimeError("Device handle is not initialized")
        if freq is None:
            raise ValueError(f"Center frequency cannot be None")
        if freq < 100000 or freq > 14.5e9:
            raise ValueError(f"Invalid center frequency: {freq}\nValid center frequencies are between 100 kHz and 14.5 GHz")
        
        print(f"Setting IQ center frequency to: {freq}Hz")
        self.center_frequency = freq
        sp_set_IQ_center_freq(self.handle, freq)
        
    def set_iq_sample_rate(self, sample_rate: float):
        if self.handle is None:
            raise RuntimeError("Device handle is not initialized")
        if sample_rate is None:
            raise ValueError(f"Sample rate cannot be None")
        if sample_rate not in [61.44e6, 30.72e6, 15.36e6, 7.68e6, 3.84e6, 1.92e6, 960e3, 480e3, 240e3, 120e3, 60e3, 30e3]:
            raise ValueError(f"Invalid sample rate: {sample_rate}\nValid sample rates are: [61.44e6, 30.72e6, 15.36e6, 7.68e6, 3.84e6, 1.92e6, 960e3, 480e3, 240e3, 120e3, 60e3, 30e3]")
        
        decimation = int(61.44e6 / sample_rate)
        print(f"Setting IQ sample rate to: {sample_rate}Hz (decimation: {decimation})")
        self.sample_rate = sample_rate
        sp_set_IQ_sample_rate(self.handle, decimation)
        
    def set_iq_bandwidth(self, bandwidth: float):
        if self.handle is None:
            raise RuntimeError("Device handle is not initialized")
        if bandwidth is None:
            raise ValueError(f"Bandwidth cannot be None")
        if bandwidth < 1e3 or bandwidth > 41.5e6:
            raise ValueError(f"Invalid bandwidth: {bandwidth}\nValid bandwidths are between 1 kHz and 41.5 MHz")
        
        print(f"Setting IQ bandwidth to: {bandwidth}Hz")
        self.bandwidth = bandwidth
        sp_set_IQ_bandwidth(self.handle, bandwidth)
            
    def get_config(self):
        if self.handle is None:
            raise RuntimeError("Device handle is not initialized")
        return {
            "iq_ref_level": self.ref_level,
            "iq_data_type": self.data_type,
            "iq_center_frequency": self.center_frequency,
            "iq_sample_rate": self.sample_rate,
            "iq_bandwidth": self.bandwidth,
            "mode": self.mode
        }
    
    def close(self):
        if self.handle is not None:
            sp_close_device(self.handle)
            self.handle = None
            print(f"Device closed")
    
    
    