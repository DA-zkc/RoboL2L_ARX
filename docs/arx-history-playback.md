# ARX history video playback

In Run history, select a run and a program revision, then choose **Play recording** beside the camera and channel. The native player supports pause, seek and fullscreen. **Download original MP4** retrieves the original evidence. New clips may need a short time to process; use **Retry playback** if necessary.

The standalone user timer `arx-video-previews.timer` runs a single low-priority FFmpeg worker. It reads completed physical recording receipts, verifies the encoded frame count, and publishes a fast-start H.264 copy beside its source under the `.browser.mp4` suffix. The run JSON, MP4 evidence and metric depth ZIP are unchanged. Whole-directory exports can include the separately named playback copies. Deleting a run also removes its copies. The worker does not open hardware, call the Runtime or own a listening port. A new install needs system FFmpeg with libx264 and ffprobe. Install only the two media units shown below from the ARX checkout.

```sh
systemctl --user link "$PWD/studio_preview/units/arx-video-previews.service"
systemctl --user enable --now "$PWD/studio_preview/units/arx-video-previews.timer"
```

The operator page reads the playback file through the existing same-origin video endpoint. A browser worker scoped to `/panel` handles byte-range reads only for virtual recording URLs. It keeps up to two recently accessed playback blobs in memory, with no persistent browser cache. Experiment, safety, and manual-control requests pass directly to the station. If browser workers are unavailable, the page uses native sequential MP4 playback and seeking depends on server support.
