#!/bin/bash
# Install what the project needs on Debian 13. Run: sudo install/setup-debian.sh
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y \
  curl ca-certificates git procps iproute2 \
  python3 python3-aiohttp \
  xvfb xauth x11-utils x11-apps imagemagick xdotool \
  libhamlib-utils alsa-utils chromium fonts-dejavu \
  build-essential gfortran cmake pkg-config \
  qtbase5-dev qttools5-dev qttools5-dev-tools qtmultimedia5-dev \
  libqt5serialport5-dev libqt5websockets5-dev libqt5sql5-sqlite libqt5multimedia5-plugins \
  libfftw3-dev libhamlib-dev libusb-1.0-0-dev libudev-dev libreadline-dev libboost-log-dev
echo "done"
