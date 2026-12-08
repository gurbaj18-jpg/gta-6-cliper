export interface VideoJob {
  id: string;
  status: string;
  video_url: string | null;
  thumbnail_url: string | null;
  yt_title: string | null;
  yt_description: string | null;
  ig_caption: string | null;
  hashtags: string[] | null;
  created_at: string;
  updated_at?: string;
}
