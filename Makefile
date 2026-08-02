.PHONY: test clean

# Requires an SP145 to be connected — this drives the real device.
test:
	python3 test_sp.py

clean:
	rm -f test_recording*.iq
	rm -rf __pycache__ spdevice/__pycache__
