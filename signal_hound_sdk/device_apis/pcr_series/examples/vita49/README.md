# Signal Hound PCR4200 API - Vita49 redirect and ingestion

For support please contact support@signalhound.com.

## Prerequisites

Visual Studio 2019

## Purpose

The vita49_redirect project enables the user to configure a PCR to stream Vita49 data to specific network destination. the pcr_v49_ingestor 
ingests the stream that the vita49_redirect project generates. 

## Setup

vita49_redirect : 
 - Update mac, hostIP, and port to those of the PC you will be running the pcr_v49_ingestor on. 

pcr_v49_ingestor :
 - In pcr_v49_ingestor.cpp update PC_ADDR, PCR_ADDR, and PCR_PORT to reflect the IP addressed and ports being used
 - Run the application from Visual Studio

## Usage

vita49_redirect : 
 - Run the application from Visual Studio

pcr_v49_ingestor :
 - Run the application from Visual Studio after you have run the vita49_redirect
