import React, { useState } from 'react';
import { ActivityIndicator, Image, Linking, Platform, Pressable, StyleSheet, Text, View } from 'react-native';

interface Props {
  thumbnailUrl: string | null;
}

export default function ThumbnailCard({ thumbnailUrl }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!thumbnailUrl) return null;

  const download = async () => {
    setBusy(true);
    setError(null);
    try {
      if (Platform.OS === 'web') {
        const res = await fetch(thumbnailUrl);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const objectUrl = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = objectUrl;
        link.download = 'thumbnail.jpg';
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
      } else {
        await Linking.openURL(thumbnailUrl);
      }
    } catch {
      setError('Download failed. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={styles.card}>
      <Text style={styles.heading}>Cover Thumbnail</Text>
      <Image
        source={{ uri: thumbnailUrl }}
        style={styles.image}
        resizeMode="cover"
        accessibilityLabel="Generated Shorts cover thumbnail"
      />
      <Pressable
        style={({ pressed }) => [styles.button, pressed && styles.buttonPressed]}
        onPress={download}
        disabled={busy}
        accessibilityRole="button"
      >
        {busy ? <ActivityIndicator color="#000000" /> : <Text style={styles.buttonText}>Download Thumbnail</Text>}
      </Pressable>
      {error && <Text style={styles.error}>{error}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: '#15151c',
    borderRadius: 16,
    padding: 16,
    gap: 12,
    marginTop: 16,
  },
  heading: {
    color: '#ffffff',
    fontSize: 16,
    fontWeight: '700',
  },
  image: {
    width: '100%',
    maxWidth: 280,
    aspectRatio: 9 / 16,
    alignSelf: 'center',
    borderRadius: 12,
    backgroundColor: '#000000',
  },
  button: {
    backgroundColor: '#ffd600',
    paddingVertical: 12,
    borderRadius: 10,
    alignItems: 'center',
  },
  buttonPressed: {
    opacity: 0.8,
  },
  buttonText: {
    color: '#000000',
    fontWeight: '700',
  },
  error: {
    color: '#ff5252',
    fontSize: 13,
  },
});
