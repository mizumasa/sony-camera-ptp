# sony-camera-ptp

Windows、Linux、macOSからSonyカメラをUSB/PTP経由で制御するためのPythonラッパーです。

このフォルダは `CameraRemoteCommand-2.02.00` の外側にあり、SDKフォルダの内容を変更しません。ネイティブブリッジは `native/`、利用例は `examples/` に分離しています。

## Python API

```python
from sony_camera_ptp import CameraManager

manager = CameraManager()
devices = manager.enumerate()

with manager.connect(devices[0]) as camera:
    camera.open_session()
    camera.capture()
    camera.capture_to("photo.jpg", object_handle=0xFFFFC001)
    camera.close_session()
```

## ローカルインストール

libusbの開発ファイルを用意した環境では、次のコマンドでwheel相当のローカルインストールを行えます。`CameraRemoteCommand-2.02.00` は不要です。

```bash
python -m pip install .
```

## GitHub Actions / PyPI

リポジトリのGitHub Actionsは、Windows x64、Linux x86_64、macOS Intel、macOS
Apple Silicon向けのwheelを自動生成します。リリース手順とPyPI Trusted Publishingの
初回設定は、ルートの [RELEASING.md](../RELEASING.md) を参照してください。

ライブビュー表示にはOpenCVを追加します。

```bash
python -m pip install ".[liveview]"
python examples/liveview_imshow.py
```

生成された各OS・各アーキテクチャ用wheelには、Pythonコードとネイティブブリッジだけを含めます。

複数台の場合は、各デバイスを個別に接続できます。

```python
with manager.connect_all() as cameras:
    for camera in cameras:
        camera.open_session()
        camera.capture(f"{camera.info.serial_number or camera.info.device_address}.jpg")
        camera.close_session()
```

## 重要な配布方針

`CameraRemoteCommand-2.02.00` のサンプルを参照したプロトコル実装ですが、ビルド時・実行時にSDKフォルダは参照しません。

ネイティブブリッジのビルドにはlibusb-1.0が必要です。Python層だけはネイティブライブラリなしでもインストールでき、接続時に分かりやすいエラーを返します。

## 予定するwheel

- Windows: `win_amd64`
- Linux: `manylinux` / `linux_x86_64`、必要に応じてaarch64
- macOS: `universal2`（arm64 + x86_64）

実カメラを使った動作確認には、対象OS、libusb、対象カメラが必要です。
