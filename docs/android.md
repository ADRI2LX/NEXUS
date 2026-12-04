# Android experimental access (Termux)

This is a local browser workspace, not a native APK. Android build compatibility has not been tested on a physical device. Use a current trusted Termux installation; package and Rust dependency availability may vary.

In Termux:

    pkg update
    pkg install git rust python clang make pkg-config
    git clone https://github.com/ADRI2LX/NEXUS.git
    cd NEXUS
    python tools/start_local.py

Open http://127.0.0.1:8080 on the same phone while Termux is running. No public bind or cloud dependency is needed after dependencies are installed. Keep keys and library in private Termux storage. Do not use shared storage for signing keys. Background process restrictions may stop the server. Stop with Ctrl+C.

If compilation fails, capture the exact error. The Linux, Windows and macOS CI builds do not establish Android support. No Ollama installation or Bluetooth/Wi-Fi Direct integration is provided by this launcher.
