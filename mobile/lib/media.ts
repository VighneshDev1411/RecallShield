import { ImageManipulator, SaveFormat } from "expo-image-manipulator";
import * as ImagePicker from "expo-image-picker";
import { Alert, Linking, Platform } from "react-native";
import { notify } from "./dialog";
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

function explainDenied(kind: "camera" | "photos") {
  if (Platform.OS === "web") {
    notify(kind === "camera" ? "Camera access is off" : "Photo access is off", "Allow access in your browser settings to use photo search.");
    return;
  }
  Alert.alert(
    kind === "camera" ? "Camera access is off" : "Photo access is off",
    "You can allow access in Settings to use photo search.",
    [
      { text: "Not now", style: "cancel" },
      { text: "Open Settings", onPress: () => void Linking.openSettings() },
    ],
  );
}

export async function pickImage(source: "camera" | "library"): Promise<PickedImage | null> {
  if (source === "camera") {
    const permission = await ImagePicker.requestCameraPermissionsAsync();
    if (!permission.granted) {
      explainDenied("camera");
      return null;
    }
  }
  const options: ImagePicker.ImagePickerOptions = { mediaTypes: ["images"], quality: 1, exif: false, allowsEditing: false };
  const result = source === "camera" ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options);
  if (result.canceled) return null;
  const asset = result.assets[0];
  if (!asset) return null;
  return toJpeg(asset);
}
