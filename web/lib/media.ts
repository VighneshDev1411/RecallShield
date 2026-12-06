import { ImageManipulator, SaveFormat } from "expo-image-manipulator";
import * as ImagePicker from "expo-image-picker";
import type { PickedImage } from "./types";

const MAX_EDGE = 1600;

async function toJpeg(asset: ImagePicker.ImagePickerAsset): Promise<PickedImage> {
  const context = ImageManipulator.manipulate(asset.uri);
  const longest = Math.max(asset.width, asset.height);
  if (longest > MAX_EDGE) {
    if (asset.width >= asset.height) context.resize({ width: MAX_EDGE });
    else context.resize({ height: MAX_EDGE });
  }
  const rendered = await context.renderAsync();
  const saved = await rendered.saveAsync({ format: SaveFormat.JPEG, compress: 0.85 });
  return {
    uri: saved.uri,
    mimeType: "image/jpeg",
    fileName: `photo-${Date.now()}.jpg`,
    width: saved.width,
    height: saved.height,
  };
}

export async function pickImage(): Promise<PickedImage | null> {
  const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 1, exif: false, allowsEditing: false });
  if (result.canceled) return null;
  const asset = result.assets[0];
  if (!asset) return null;
  return toJpeg(asset);
}
