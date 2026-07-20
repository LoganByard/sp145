/** [setPortExample] */

#include <cstdio>

#include "rfs_api.h"

#ifdef _WIN32 // Windows
    #define DEFAULT_SERIAL_PORT 1
#else // Linux
    #define DEFAULT_SERIAL_PORT 0
#endif

void rfs_example_set_port()
{
    // Change this from default to actual port number (see README for details)
    const int serialPort = DEFAULT_SERIAL_PORT;

    // Convenience function to quickly set port
    rfsQuickSetPort(serialPort, 1);

    // For greater speed when switching ports repeatedly    
    int handle = -1;
    RfsStatus status = rfsNoError;

    // Open device and check status
    rfsOpenDevice(serialPort, &handle);    
    if (status != rfsNoError) {
        printf("Unable to open device\n");
        exit(-1);
    }        

    // Set to RF port 1, 2, 3
    rfsSetPort(handle, 1);
    rfsSetPort(handle, 2);
    rfsSetPort(handle, 3);

    // Done with device
    rfsCloseDevice(device);
}

/** [setPortExample] */
