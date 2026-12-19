// Same-origin worker for recorded-video ranges. This URL is used by installed desks.
"use strict";
if (typeof document === "undefined" && self.location.search === "?recording-ranges-v1") {
  importScripts("/assets/recording-ranges.js");
}
