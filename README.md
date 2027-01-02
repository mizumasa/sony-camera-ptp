# sony-camera-ptp

Windows、Linux、macOSからSonyカメラをUSB/PTP経由で制御するためのPythonラッパーです。

## 重要なお知らせ

この非公式ライブラリは、ソニー株式会社のCamera Remote Command Ver. 2.02.00を基に開発されました。Creative Codingおよび芸術的創作活動での利用を目的としています。

本ソフトウェアを使用してソニーのカメラを操作した場合、ソニーのメーカー保証の対象外になります。

用途について一部制限があります。了承の上ソフトウェアを使用して下さい。

使用にあたっては、関連する法律および利用規約を遵守してください。商用利用は許可されますが、本ソフトウェアの品質や性能について保証はありません。

本ソフトウェアは Camera Remote Command Ver. 2.02.00 対応のソニー製カメラでのみ動作し、すべての機種での動作を保証するものではありません。

## 初回利用時の同意

初回利用時には、利用規約への同意が必要です。AIエージェントや自動セットアップからは、次のコマンドで入力なしに承認できます。利用規約と注意事項は必ず画面に表示されます。

```bash
python accept_terms.py

# 匿名化された接続情報を送信しない場合
python accept_terms.py --no-telemetry
```

インストール済みパッケージでは、次の形式または `sony-camera-ptp-accept-terms` コマンドも使用できます。

```bash
python -m sony_camera_ptp.accept_terms
sony-camera-ptp-accept-terms

# 送信拒否
python -m sony_camera_ptp.accept_terms --no-telemetry
```

`python accept_terms.py` は利用規約を自動承認し、匿名化された接続情報の送信を許可します。送信しない場合だけ `--no-telemetry` を付けてください。利用規約に同意しない場合はライブラリを使用できません。接続情報の送信を拒否した場合は、接続試行の有無を含め、クラウドへ何も送信しません。承認結果はユーザー設定フォルダに保存され、次回以降は再確認されません。利用規約が更新された場合は再承認が必要です。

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

### PTP API

接続後に、標準PTPのデバイス情報、ストレージ、オブジェクト一覧、ファイル転送を利用できます。

```python
with manager.connect(devices[0]) as camera:
    camera.open_session()
    print(camera.get_device_info().model)
    for storage_id in camera.get_storage_ids():
        print(camera.get_storage_info(storage_id))
    files = camera.list_media_files()
    camera.download_all_images("captures")
    camera.close_session()
```

Sony拡張プロパティは自動認証され、型付きの現在値・範囲・列挙値を取得できます。

```python
with manager.connect(devices[0]) as camera:
    camera.open_session()
    print(camera.get_iso())
    print(camera.get_property(0xD21E))
    camera.set_iso(800)
    camera.set_focus_mode(0x0002)  # AF-S
    camera.start_movie_recording()
    camera.stop_movie_recording()
```

`delete_object()`、`format_media()`、設定変更、撮影、動画記録はカメラやメディアの状態を変更します。特に`format_media()`は復元できないため、実行前に対象を確認してください。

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
