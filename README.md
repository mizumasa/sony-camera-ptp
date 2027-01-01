# sony-camera-ptp

Windows、Linux、macOSからSonyカメラをUSB/PTP経由で制御するためのPythonラッパーです。

## 重要なお知らせ

この非公式ライブラリは、ソニー株式会社のCamera Remote Command Ver. 2.02.00を基に開発されました。Creative Codingおよび芸術的創作活動での利用を目的としています。

本ソフトウェアを使用してソニーのカメラを操作した場合、ソニーのメーカー保証の対象外になります。

用途について一部制限があります。了承の上ソフトウェアを使用して下さい。

使用にあたっては、関連する法律および利用規約を遵守してください。商用利用は許可されますが、本ソフトウェアの品質や性能について保証はありません。

本ソフトウェアは Camera Remote Command Ver. 2.02.00 対応のソニー製カメラでのみ動作し、すべての機種での動作を保証するものではありません。

## Python API

```python
from sony_camera_ptp import CameraManager

manager = CameraManager()
devices = manager.enumerate()

with manager.connect(devices[0]) as camera:
    camera.open_session()
    result = camera.capture_still("captures/photo.jpg", save_media="both")
    print(result.path)
    camera.close_session()
```

静止画の保存先は `capture_still()` に指定できます。未指定なら実行フォルダ直下、フォルダを指定した場合はそのフォルダ直下に、カメラ内のファイル名（例: `DSC00001.JPG`）で保存します。ファイル名を指定した場合はその名前で保存します。親フォルダが存在しない場合は自動作成されます。`save_media` は `"host"`、`"camera"`、`"both"` を指定でき、デフォルトはPCとカメラのメモリーカード両方です。最初に認識されたカメラで撮影するサンプルは次のコマンドで実行できます。

```bash
python examples/capture_still.py
python examples/capture_still.py --output captures
python examples/capture_still.py --output captures/my-photo.jpg
```

## ローカルインストール

libusbの開発ファイルを用意した環境では、次のコマンドでwheel相当のローカルインストールを行えます。

```bash
python -m pip install .
```

## GitHub Actions / PyPI

リポジトリのGitHub Actionsは、Windows x64、Linux x86_64、macOS Intel、macOS
Apple Silicon向けのwheelを自動生成します。リリース手順とPyPI Trusted Publishingの
初回設定は [RELEASING.md](RELEASING.md) を参照してください。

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
        try:
            filename = f"captures/{camera.info.serial_number or camera.info.device_address}.jpg"
            camera.capture_still(filename)
        finally:
            camera.close_session()
```

## 重要な配布方針

ネイティブブリッジのビルドにはlibusb-1.0が必要です。Python層だけはネイティブライブラリなしでもインストールでき、接続時に分かりやすいエラーを返します。
