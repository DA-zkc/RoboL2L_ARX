// The running station already serves /studio.js at the origin root. Its worker
// entry can therefore control /panel without widening any HTTP or CSP permissions.
let preparing;
async function enableSeek() {
  if (!navigator.serviceWorker || location.pathname !== "/panel") return false;
  const sw = navigator.serviceWorker, script = new URL("/studio.js?recording-ranges-v1",location).href;
  const controls = () => sw.controller?.scriptURL === script;
  if (controls()) return true;
  const existing = await sw.getRegistration(location.href);
  if (existing && (existing.active || existing.installing || existing.waiting)?.scriptURL !== script) return false;
  await sw.register(script,{scope:"/panel"});
  if (controls()) return true;
  return new Promise(resolve=>{
    const done=()=>{if(controls()) finish(true);};
    const finish=value=>{clearTimeout(timer);sw.removeEventListener("controllerchange",done);resolve(value);};
    const timer=setTimeout(()=>finish(false),3500);
    sw.addEventListener("controllerchange",done);done();
  });
}
document.addEventListener("click",async event=>{
  const button=event.target.closest?.("[data-play-recording]");
  if (!button || button.disabled) return;
  const figure=button.closest("figure"), video=figure.querySelector("video"), message=figure.querySelector("[role=status]");
  button.disabled=true;
  try {
    message.textContent="Loading recording…";
    preparing ??= enableSeek().catch(()=>false);
    const seek=await preparing;
    if (!seek) preparing=null;
    if (!figure.isConnected) return;
    video.src=seek ? video.dataset.stream : video.dataset.direct;
    video.hidden=false; video.muted=true;
    await video.play();
    button.hidden=true;message.textContent="";
  } catch {
    button.textContent="Retry playback";
    message.textContent="Preview unavailable. A new recording may still be processing.";
  } finally {button.disabled=false;}
});
