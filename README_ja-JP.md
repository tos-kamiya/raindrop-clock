# raindrop-clock

[English README](README.md)

斜めになったガラスの面に雨粒が落ち、流れ、溜まって、時刻 (`HH:MM`) を描くデスクトップ時計です。

![ブラウザで動く raindrop-clock の Web 版](screenshot-web.png)

**ブラウザで試す: <https://tos-kamiya.github.io/raindrop-clock/>**

- ガラス面を格子 (セル) に分けた水のシミュレーションで動いています。1 セルが最小の水滴で、水滴の移動もセル単位です
- 雨粒はガラスのランダムな位置に落ちます。ほとんどの時間は止まっていて、たまにスッと流れます
- 数字の部分は水が留まりやすく (親水性)、そこに溜まった水が数字になります。分が変わると、古い数字の水は玉になって垂れていき、新しい数字が描かれます
- 位置や形には毎回ランダムなゆらぎが入るので、同じ画面は二度と現れません

## ブラウザで試す

Web 版が <https://tos-kamiya.github.io/raindrop-clock/> で動きます。テーマは `scene` だけで、ブラウザのウィンドウいっぱいに表示されます。ダブルクリックか F キーで全画面、スペースキーで一時停止します。

## 動作環境

- Python 3.11 以上
- PySide6、NumPy (自動でインストールされます)
- Linux のデスクトップ (X11 または Wayland)。Ubuntu (Wayland) で開発・確認しています

## インストール

[PyPI](https://pypi.org/project/raindrop-clock/) から [pipx](https://pipx.pypa.io/) でコマンドとしてインストールします:

```console
pipx install raindrop-clock
```

続けて、デスクトップのアプリのメニューに登録します (「Raindrop Clock」として表示されます):

```console
raindrop-clock --install-desktop
```

`~/.local/share` (または `$XDG_DATA_HOME`) の下にデスクトップエントリとアイコンを書き込みます。一緒に指定したオプションは、メニューから起動するときに使われます。例: `raindrop-clock --install-desktop --theme transparent-70 --window-size 800,600`。変えるときは、もう一度実行してください。

端末から `raindrop-clock [オプション]` で起動することもできます。

`raindrop-clock-gui` は、ショートカットやランチャーから起動するための同じプログラムです。Windows ではコンソールのウィンドウを開かずに起動します (Windows での動作は確認していません)。`--install-desktop` は Linux 専用です。

アンインストール:

```console
raindrop-clock --uninstall-desktop
pipx uninstall raindrop-clock
```

## GNOME 拡張 (試作)

`gnome-shell-extension/` には、GNOME Shell の拡張機能として動く版が入っています。デスクトップの壁紙のすぐ上 (またはウィンドウの前) に時計を表示し、Python は使いません。試作の段階です: 動作を確認したのは GNOME Shell 50 だけで、GNOME Shell の中で動くため、Shell 自身の CPU 時間を使います (CPU 1 コアのおよそ 5 分の 1)。アニメーションがカクつくことがあります。

インストールは、ソースを取得してインストール用のスクリプトを実行します (GNOME Shell に付属の `gnome-extensions` コマンドを使います):

```console
git clone https://github.com/tos-kamiya/raindrop-clock
cd raindrop-clock/gnome-shell-extension
./install.sh
```

Wayland では、初めてインストールしたあとに一度ログアウトしてログインし直してください。そのあと、「拡張機能」アプリか、次のコマンドで有効にします:

```console
gnome-extensions enable raindrop-clock@tos-kamiya.github.com
```

時計はドラッグで移動できます。時計を右クリックするか、パネルのメニューの Settings で設定 (テーマ、曇りの不透明度、大きさ、ウィンドウの前に出すか、位置のリセット) を開けます。パネルのメニューからは、テーマと大きさのプリセット (S 480×180、M 720×270、L 960×360) も選べます。

更新するときは、ソースを更新して `./install.sh` をもう一度実行し、ログインし直してください。アンインストール:

```console
gnome-extensions uninstall raindrop-clock@tos-kamiya.github.com
```

## 操作

| 操作 | 内容 |
|---|---|
| 左ドラッグ | ウィンドウの移動 (枠なしのとき) |
| 右下の角をドラッグ | ウィンドウのサイズ変更 (枠なしのとき) |
| 右クリック | メニュー (Theme・Full Screen・Pause・Debug Overlay・Quit) |
| ダブルクリック / F11 | 全画面の切り替え |
| Space | 一時停止 |
| D | デバッグ表示 (数字のマスク・埋まり率) |
| T | 1 分進める (デバッグ表示中のみ) |
| Esc / Q | 終了 |

## オプション

| オプション | 内容 |
|---|---|
| `--window-frame {frameless,window}` | 枠なし (既定) / 通常の枠 |
| `--theme scene` | 曇りガラス越しの景色 (既定) |
| `--theme transparent-N` | デスクトップの前の曇りガラス。N は曇りの不透明度 (10〜90、10 刻み)。`transparent` は `transparent-40` |
| `--window-size W,H` | ウィンドウの大きさ (既定 `960,360`)。`800x600` の形や、`--size` でも指定できる |
| `--background IMAGE` | `scene` テーマの背景に使う画像ファイル (PNG, JPEG など)。縦横比を保ってウィンドウ全体を覆うように拡大縮小し、はみ出した部分は中央に合わせて切り取る。省略すると景色を生成する |
| `--fullscreen` | 全画面で起動 |
| `--cell N` | セル (最小の水滴) の大きさ px。偶数 (既定 8)。小さいほど細かく、重くなる |
| `--render-px N` | 水滴の陰影を計算する格子の大きさ px (既定 2)。`--cell` を割り切れる値。大きいほど軽く、水滴の縁が粗くなる |
| `--fps N` | 1 秒あたりの更新回数 (既定 15)。少ないほど軽い |
| `--warmup SEC` | 起動時に先に進めておく秒数 (既定 40)。起動直後から時刻が読めるようにするため |
| `--seed N` | 乱数のシード。水滴の動きと、生成する景色を再現する |
| `--screenshot PATH` | ウィンドウを出さずに PNG を保存して終了 (`--screenshot-after SEC` でさらに進める) |
| `--install-desktop` | アプリのメニューに登録する。一緒に指定したオプションで起動するようになる ([インストール](#インストール) を参照) |
| `--uninstall-desktop` | アプリのメニューへの登録を削除する |

例:

```console
raindrop-clock --theme transparent-70
raindrop-clock --background ~/Pictures/photo.jpg --window-size 800,600
raindrop-clock --window-frame window --fullscreen
```

計算量はウィンドウの大きさによらず一定です (内部では、面積が約 960x540 相当で縦横比をウィンドウに合わせた解像度で計算し、表示時に拡大します)。

### 透過テーマについて

`--theme transparent-N` では、背景がデスクトップの前に置いた曇りガラスになり、濡れた跡や水滴の部分は曇りが取れてデスクトップが透けて見えます。ウィンドウの透過に対応したデスクトップ環境 (コンポジタ) が必要です。

### うまく起動しないとき

X11 で `Could not load the Qt platform plugin "xcb"` と表示されて起動しない場合は、`libxcb-cursor0` をインストールしてください:

```console
sudo apt install libxcb-cursor0
```

## 開発

```console
git clone https://github.com/tos-kamiya/raindrop-clock
cd raindrop-clock
uv sync --extra dev
uv run raindrop-clock
uv run pytest
```

Web 版は `web/` にあります。シミュレーションと描画のコード (`sim.js`、`render.js`) は、シンボリックリンクで GNOME 拡張と共有しています。手元で試すには `python3 -m http.server -d web` を実行して <http://localhost:8000/> を開きます。`main` に push すると GitHub Pages に公開されます。

`experiments/` には、開発途中の実験 (pygame 版) が入っています。リポジトリの決まりごとは [AGENTS.md](AGENTS.md)、リリース履歴は [release-notes.md](release-notes.md) を見てください。

## ライセンス

`raindrop-clock` は [MIT](https://spdx.org/licenses/MIT.html) ライセンスで配布しています。
