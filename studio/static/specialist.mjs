// English presentation of existing, bilingual specialist controls. Keep operator
// input, source, raw evidence and native messages without a translation intact.
const han = /[\u3400-\u9fff]/;
const selector = 'h1,h2,h3,h4,button,label,summary,legend,nav a,.studio-connection,.studio-station,.studio-skip,option,.studio-navgroup,.step-label,figcaption,header a,#studio-subtitle,[role=status]';
const raw = 'pre,code,textarea,[contenteditable=true],.exp-vsummary,.exp-record-body,.exp-trail,.cap-message';
function pair(text) {
  const idx=text.indexOf(' / ');
  if(idx<0 || !han.test(text.slice(0,idx)))return text;
  const en=text.slice(idx+3);
  return en && !han.test(en) ? en : text;
}
function paint(el){
  if(!el.matches(selector)||el.closest(raw))return;
  for(const a of ['title','aria-label','placeholder']){
    const v=el.getAttribute(a);if(v&&pair(v)!==v)el.setAttribute(a,pair(v));
  }
  for(const node of el.childNodes){
    if(node.nodeType!==Node.TEXT_NODE)continue;
    const val=node.data;let txt=pair(val);const next=node.nextElementSibling;
    if(next?.matches('small,[lang=en]')&&/^(H[1-4]|A|SUMMARY|SPAN)$/.test(el.tagName)&&han.test(val)&&!han.test(next.textContent)&&next.textContent.trim()&&!/^[\d\W]/.test(next.textContent.trim()))txt=' ';
    if(val.trim()==='双臂手眼标定')txt='Dual-arm hand–eye calibration ';
    if(txt!==val)node.data=txt;
  }
}
function update(root){if(root.nodeType!==Node.ELEMENT_NODE||root.closest(raw))return;paint(root);root.querySelectorAll(selector).forEach(paint)}
if(new URLSearchParams(location.search).get('lang')==='en'){
  document.documentElement.lang='en';update(document.body);
  new MutationObserver(records=>{for(const r of records){
    if(r.type==='characterData'){const el=r.target.parentElement?.closest(selector);if(el)paint(el)}
    else{paint(r.target);for(const n of r.addedNodes)if(n.nodeType===Node.ELEMENT_NODE)update(n)}
  }}).observe(document.body,{childList:true,subtree:true,characterData:true});
}
