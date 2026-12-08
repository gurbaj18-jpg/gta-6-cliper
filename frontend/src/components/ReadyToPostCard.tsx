import React, { useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import * as Clipboard from 'expo-clipboard';

interface Props {
  ytTitle: string | null;
  ytDescription: string | null;
  igCaption: string | null;
  hashtags: string[] | null;
}

type CopyKey = 'title' | 'description' | 'caption' | 'hashtags';

const TOAST_MS = 1600;

export default function ReadyToPostCard({ ytTitle, ytDescription, igCaption, hashtags }: Props) {
  const [copied, setCopied] = useState<CopyKey | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, []);

  const copy = async (key: CopyKey, value: string) => {
    if (!value) return;
    await Clipboard.setStringAsync(value);
    setCopied(key);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopied(null), TOAST_MS);
  };

  const rows: { key: CopyKey; label: string; value: string }[] = [
    { key: 'title', label: 'YouTube Shorts Title', value: ytTitle ?? '' },
    { key: 'description', label: 'YouTube Description', value: ytDescription ?? '' },
    { key: 'caption', label: 'Instagram Reels Caption', value: igCaption ?? '' },
    { key: 'hashtags', label: 'Hashtags', value: (hashtags ?? []).join(' ') },
  ];

  return (
    <View style={styles.card}>
      <Text style={styles.heading}>Ready-to-Post Metadata</Text>
      {rows.map((row) => (
        <View key={row.key} style={styles.row}>
          <View style={styles.rowText}>
            <Text style={styles.label}>{row.label}</Text>
            <Text style={styles.value} numberOfLines={row.key === 'description' ? 3 : 2}>
              {row.value || '—'}
            </Text>
          </View>
          <Pressable
            style={({ pressed }) => [styles.button, pressed && styles.buttonPressed, !row.value && styles.buttonDisabled]}
            onPress={() => copy(row.key, row.value)}
            disabled={!row.value}
            accessibilityRole="button"
            accessibilityLabel={`Copy ${row.label}`}
          >
            <Text style={styles.buttonText}>{copied === row.key ? 'Copied!' : 'Copy'}</Text>
          </Pressable>
        </View>
      ))}
      {copied && (
        <View style={styles.toast} pointerEvents="none">
          <Text style={styles.toastText}>Copied!</Text>
        </View>
      )}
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
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  rowText: {
    flex: 1,
  },
  label: {
    color: '#9a9aa8',
    fontSize: 12,
    fontWeight: '600',
    textTransform: 'uppercase',
  },
  value: {
    color: '#f2f2f5',
    fontSize: 14,
    marginTop: 2,
  },
  button: {
    backgroundColor: '#ffd600',
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 10,
    minWidth: 84,
    alignItems: 'center',
  },
  buttonPressed: {
    opacity: 0.8,
  },
  buttonDisabled: {
    opacity: 0.4,
  },
  buttonText: {
    color: '#000000',
    fontWeight: '700',
  },
  toast: {
    position: 'absolute',
    bottom: 12,
    alignSelf: 'center',
    backgroundColor: '#00c853',
    paddingHorizontal: 16,
    paddingVertical: 8,
    borderRadius: 999,
  },
  toastText: {
    color: '#000000',
    fontWeight: '700',
  },
});
