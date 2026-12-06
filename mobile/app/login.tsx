import { useRef, useState } from "react";
import { KeyboardAvoidingView, ScrollView, StyleSheet, View, type TextInputInstance } from "react-native";
import Animated, { FadeIn } from "react-native-reanimated";
import { ModalFrame } from "@/components/ModalFrame";
import { Button } from "@/components/Button";
import { Field } from "@/components/Field";
import { Icon } from "@/components/Icon";
import { Banner } from "@/components/Surfaces";
import { haptic } from "@/components/Tap";
import { Text } from "@/components/Text";
import { describeError } from "@/lib/api";
import { useSession } from "@/lib/session";
import { space, useTheme } from "@/lib/theme";
import { goBack } from "@/lib/navigation";

export default function LoginSheet() {
  const { colors } = useTheme();
  const { login, apiUrl } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const passwordRef = useRef<TextInputInstance>(null);

  async function submit() {
    if (!email.trim() || !password) {
      setError("Enter your email and password.");
      haptic("warning");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await login(email.trim(), password);
      haptic("success");
      goBack();
    } catch (caught) {
      haptic("warning");
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <ModalFrame height={640} width={520}>
      <KeyboardAvoidingView behavior="padding" style={styles.flex}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
          <View style={[styles.badge, { backgroundColor: colors.primary }]}>
            <Icon name="shield.lefthalf.filled" size={26} color={colors.onPrimary} />
          </View>
          <View style={styles.head}>
            <Text variant="title">Welcome back</Text>
            <Text variant="callout" tint="soft">
              Sign in to keep a private list of your products and get alerts when a new notice matches one.
            </Text>
          </View>
          {error ? (
            <Animated.View entering={FadeIn}>
              <Banner tone="matched" icon="exclamationmark.triangle.fill">
                {error}
              </Banner>
            </Animated.View>
          ) : null}
          <Field
            testID="login-email"
            label="Email"
            value={email}
            onChangeText={setEmail}
            autoCapitalize="none"
            autoComplete="email"
            keyboardType="email-address"
            textContentType="username"
            returnKeyType="next"
            onSubmitEditing={() => passwordRef.current?.focus()}
          />
          <Field
            testID="login-password"
            ref={passwordRef}
            label="Password"
            value={password}
            onChangeText={setPassword}
            secureTextEntry
            textContentType="password"
            autoComplete="current-password"
            returnKeyType="go"
            onSubmitEditing={() => void submit()}
          />
          <Button testID="login-submit" label="Sign in" onPress={() => void submit()} loading={busy} />
          <Text variant="caption" tint="muted" align="center">
            Demo accounts are configured in the project .env file. Server: {apiUrl}
          </Text>
        </ScrollView>
      </KeyboardAvoidingView>
    </ModalFrame>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  content: { padding: space.xxl, paddingTop: space.xxxl + space.md, gap: space.lg },
  badge: { width: 52, height: 52, borderRadius: 16, alignItems: "center", justifyContent: "center" },
  head: { gap: space.sm, marginBottom: space.sm },
});
