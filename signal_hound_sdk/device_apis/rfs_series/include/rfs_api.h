// Copyright (c).2026, Signal Hound, Inc.
// For licensing information, please see the API license in the software_licenses folder

/*!
 * \file rfs_api.h
 * \brief API functions for the RFS44 and RFS8 RF switches.
 *
 * This is the main file for user accessible functions for controlling the
 * RFS44 and RFS8 RF switches.
 */

#ifndef RFS_API_H
#define RFS_API_H

#if defined(_WIN32) // Windows
    #ifdef RFS_EXPORTS
        #define RFS_API __declspec(dllexport)
    #else
        #define RFS_API
    #endif

    // bare minimum stdint typedef support
    #if _MSC_VER < 1700 // For VS2010 or earlier
        typedef signed char        int8_t;
        typedef short              int16_t;
        typedef int                int32_t;
        typedef long long          int64_t;
        typedef unsigned char      uint8_t;
        typedef unsigned short     uint16_t;
        typedef unsigned int       uint32_t;
        typedef unsigned long long uint64_t;
    #else
        #include <stdint.h>
    #endif

    #define RFS_DEPRECATED(comment) __declspec(deprecated(comment))
#else // Linux
    #include <stdint.h>
    #define RFS_API __attribute__((visibility("default")))

    #if defined(__GNUC__)
        #define RFS_DEPRECATED(comment) __attribute__((deprecated))
    #else
        #define RFS_DEPRECATED(comment) comment
    #endif
#endif

 /** Maximum number of device that can be interfaced by the API */
#define RFS_MAX_DEVICES (8)

 /** Number of RF ports available on RFS8 to route signal from RF In */
#define RFS8_RF_PORTS (8)
 /** Number of RF ports available on RFS44 to route signal from RF In */
#define RFS44_RF_PORTS (4)

/**
 * Device type
 */
typedef enum RfsDeviceType {
    /** RFS8 */
    RfsDeviceTypeRFS8 = 0,
    /** RFS44 */
    RfsDeviceTypeRFS44 = 1
} RfsDeviceType;

/**
 * Status code returned from all RFS API functions.
 */
typedef enum RfsStatus {
    /** Invalid device handle */
    rfsInvalidDeviceHandle = -6,
    /** Invalid device info */
    rfsInvalidDeviceInfo = -5,
    /** Invalid RF port number */
    rfsInvalidPortNumberErr = -4,
    /** Invalid serial port number */
    rfsInvalidSerialPortNumberErr = -3,
    /** Device disconnected */
    rfsConnectionLostErr = -2,
    /** Unable to open device */
    rfsDeviceNotFoundErr = -1,

    /** Function returned successfully */
    rfsNoError = 0,
} RfsStatus;

#ifdef __cplusplus
extern "C" {
#endif

/**
 * Open the RFS device at the specified serial port. If the device is
 * opened successfully, a handle to the function will be returned through the
 * _device_ pointer. This handle can then be used to refer to this device for
 * all future API calls.
 *
 * @param[in] serialPort Serial port of the device you wish to open.
 * 
 * @param[out] device Returns handle that can be used to interface the device.
 * If this function returns an error, the handle will be invalid.
 *
 * @return
 */
RFS_API RfsStatus rfsOpenDevice(int serialPort, int *device);

/**
 * This function should be called when you want to release the resources for a
 * device. All resources (memory, etc.) will be released, and the device will
 * become available again for use in the current process. The device handle
 * specified will no longer point to a valid device and the device must be
 * re-opened again to be used. This function should be called before the
 * process exits, but it is not strictly required.
 *
 * @param[in] device Device handle.
 *
 * @return
 */
RFS_API RfsStatus rfsCloseDevice(int device);

/**
 * Set the active RF port. The signal will be routed between RF In and the specified port.
 *
 * @param[in] device Device handle.
 *
 * @param[in] port RF port value between [1, 4] for the RFS44 or [1, 8] for the RFS8.
 *
 * @return
 */
RFS_API RfsStatus rfsSetPort(int device, int port);

/**
 * Get the active RF port. The signal is routed between RF In and this port.
 *
 * @param[in] device Device handle.
 *
 * @param[out] port Returns active RF port.
 *
 * @return
 */
RFS_API RfsStatus rfsGetPort(int device, int *port);

/**
 * Open a device, set its port, and close it.
 *
 * @param[in] device Device handle.
 *
 * @param[in] serialPort Serial port of the device whose RF port you wish to set.
 * 
 * @param[out] port RF port value between [1, 4] for the RFS44 or [1, 8] for the RFS8.
 *
 * @return
 */
RFS_API RfsStatus rfsQuickSetPort(int serialPort, int port);

/**
 * Get information about a device.
 *
 * @param[in] device Device handle.
 *
 * @param[out] deviceType Returns device type.
 * 
 * @param[out] serialNumber Returns device serial number.
 *
 * @param[out] firmware Returns device firmware version.
 * 
 * @return
 */
RFS_API RfsStatus rfsGetDeviceInfo(int device, RfsDeviceType *deviceType,
                                   unsigned int *serialNumber, unsigned int *firmware);

#ifdef __cplusplus
} // Extern "C"
#endif

#endif // RFS_API_H
