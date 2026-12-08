import React from 'react';
import { View } from 'react-native';
import ThumbnailCard from './ThumbnailCard';
import ReadyToPostCard from './ReadyToPostCard';
import type { VideoJob } from '../types';

interface Props {
  job: Pick<VideoJob, 'status' | 'thumbnail_url' | 'yt_title' | 'yt_description' | 'ig_caption' | 'hashtags'>;
}

/** Shared by the finished-result screen and My Shorts history cards. */
export default function ShortMetadataPanel({ job }: Props) {
  const hasMetadata = Boolean(job.thumbnail_url || job.yt_title || job.ig_caption);
  if (job.status !== 'done' || !hasMetadata) return null;

  return (
    <View>
      <ThumbnailCard thumbnailUrl={job.thumbnail_url} />
      <ReadyToPostCard
        ytTitle={job.yt_title}
        ytDescription={job.yt_description}
        igCaption={job.ig_caption}
        hashtags={job.hashtags}
      />
    </View>
  );
}
