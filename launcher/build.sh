#!/bin/sh
set -eu

project_dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
destination=${1:-"$project_dir/本机对话启动器.app"}
destination_dir=$(CDPATH='' cd -- "$(dirname -- "$destination")" && pwd -P)
destination="$destination_dir/$(basename -- "$destination")"

case "$destination" in
    *.app) ;;
    *) printf '输出路径必须以 .app 结尾。\n' >&2; exit 1 ;;
esac
if [ -e "$destination" ] || [ -L "$destination" ]; then
    printf '输出已存在：%s\n' "$destination" >&2
    exit 1
fi

staging=$(mktemp -d "$destination_dir/.launcher-build.XXXXXX")
trap 'rm -rf -- "$staging"' EXIT
trap 'exit 1' HUP INT TERM

bundle="$staging/本机对话启动器.app"
executable="$bundle/Contents/MacOS/LocalConversationLauncher"
mkdir -p "$bundle/Contents/MacOS" "$staging/module-cache"
cp "$project_dir/launcher/Info.plist" "$bundle/Contents/Info.plist"
plutil -lint "$bundle/Contents/Info.plist"

sdk=$(xcrun --sdk macosx --show-sdk-path)
for architecture in arm64 x86_64; do
    xcrun --sdk macosx swiftc -sdk "$sdk" -target "$architecture-apple-macos11.0" \
        -module-cache-path "$staging/module-cache" -O \
        "$project_dir/launcher/main.swift" -o "$staging/$architecture"
done
xcrun lipo -create "$staging/arm64" "$staging/x86_64" -output "$executable"
xcrun lipo "$executable" -verify_arch arm64 x86_64
codesign --force --sign - "$bundle"
codesign --verify --deep --strict "$bundle"

if [ -e "$destination" ] || [ -L "$destination" ]; then
    printf '输出已存在：%s\n' "$destination" >&2
    exit 1
fi
mv -- "$bundle" "$destination"
printf '已构建 %s\n' "$destination"
