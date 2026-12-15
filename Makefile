RACK_DIR ?= ../Rack-SDK

SOURCES += src/Ring.cpp src/RingReceiver.cpp
DISTRIBUTABLES += res README.md LICENSE bridge/ring_bridge.py bridge/requirements.txt

include $(RACK_DIR)/plugin.mk
