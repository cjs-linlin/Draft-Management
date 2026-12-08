// Injected inside the original application's closure, instead of ordinary boot.
// The controller sees only the token ZIP; there is no HTTP or debug connection.
void (async function legacyMigration() {
  const mode = legacyMigrationConfig.mode;
  const fail = message => { throw new Error(message); };
  let banner;
  const announce = (message, error = false) => {
    if (!banner) {
      banner = document.createElement('div');
      banner.id = 'nativeMigrationStatus';
      banner.setAttribute('role', 'status');
      banner.style.cssText = 'position:fixed;left:50%;top:14px;transform:translateX(-50%);z-index:2147483647;max-width:85vw;padding:12px 18px;border-radius:10px;background:#edf2f8;color:#23354b;box-shadow:0 3px 18px #17223826;font:14px sans-serif;';
      document.body.append(banner);
    }
    banner.textContent = message;
    banner.dataset.status = error ? 'failed' : 'pending';
    banner.style.color = error ? '#a22536' : '#23354b';
  };
  // Freeze before any asynchronous operation. Capture listeners also stop
  // document-level paste/drop handlers. Scrolling and selecting text remain.
  let internalDownloadActive=false,internalDownloadConsumed=false;
  const migrationFilename='draftbox-migration-'+legacyMigrationConfig.token+'.zip';
  const prevent = event => {
    const anchor=event.target;
    // The original download() creates an anchor and calls its synchronous
    // click(). Preserve exactly that one default action, never ordinary UI.
    if(mode==='export'&&internalDownloadActive&&!internalDownloadConsumed&&event.type==='click'&&event.isTrusted===false&&
       anchor?.tagName==='A'&&anchor.download===migrationFilename&&typeof anchor.href==='string'&&anchor.href.startsWith('blob:')) {
      internalDownloadConsumed=true;
      return;
    }
    event.preventDefault();event.stopImmediatePropagation();
  };
  for (const type of ['click', 'dblclick', 'contextmenu', 'paste', 'cut', 'drop', 'dragover', 'beforeinput', 'input', 'change', 'submit']) {
    document.addEventListener(type, prevent, true);
  }
  document.addEventListener('keydown', event => {
    if (!['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', 'Tab', 'Escape'].includes(event.key) &&
        !(event.ctrlKey && ['c', 'a'].includes(event.key.toLowerCase()))) prevent(event);
  }, true);
  const freezeControls = () => {
    for (const el of document.querySelectorAll('button,input,select')) el.disabled = true;
    for (const el of document.querySelectorAll('textarea')) el.readOnly = true;
    for (const el of document.querySelectorAll('[contenteditable]')) el.contentEditable = 'false';
  };
  freezeControls();
  clearTimeout(folderTimer);
  folderRevision++;
  // Defense in depth: none of the retained legacy UI callbacks may write.
  scheduleFolder = () => {};
  queueFolder = async () => null;
  restoreFolderOnEdit = () => {};
  ensureFolderPermission = async () => false;
  const readOnly = () => fail('旧版已暂停写入。');
  persist = readOnly;
  storeFolder = readOnly;
  syncDisk = readOnly;
  diskWrite = readOnly;
  chooseFolder = readOnly;
  announce(mode === 'retired' ? '旧版只读 · 请使用原生草稿箱' : '正在生成完整迁移包…');

  // Incremental SHA-256: never allocate one ArrayBuffer as large as a video.
  const K = new Uint32Array([
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
  ]);
  const rotr = (x, n) => (x >>> n) | (x << (32 - n));
  async function sha256(blob) {
    const h = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
    const w = new Uint32Array(64);
    function block(bytes, offset) {
      const view = new DataView(bytes.buffer, bytes.byteOffset + offset, 64);
      for (let i=0;i<16;i++) w[i]=view.getUint32(i*4);
      for (let i=16;i<64;i++) {
        const a=w[i-15],b=w[i-2];
        w[i]=(w[i-16]+(rotr(a,7)^rotr(a,18)^(a>>>3))+w[i-7]+(rotr(b,17)^rotr(b,19)^(b>>>10)))>>>0;
      }
      let [a,b,c,d,e,f,g,j]=h;
      for (let i=0;i<64;i++) {
        const t1=(j+(rotr(e,6)^rotr(e,11)^rotr(e,25))+((e&f)^(~e&g))+K[i]+w[i])>>>0;
        const t2=((rotr(a,2)^rotr(a,13)^rotr(a,22))+((a&b)^(a&c)^(b&c)))>>>0;
        j=g;g=f;f=e;e=(d+t1)>>>0;d=c;c=b;b=a;a=(t1+t2)>>>0;
      }
      [a,b,c,d,e,f,g,j].forEach((value,i)=>h[i]=(h[i]+value)>>>0);
    }
    const chunk=2*1024*1024;
    let pending=new Uint8Array(0);
    for(let start=0;start<blob.size;start+=chunk) {
      const bytes=new Uint8Array(await blob.slice(start,start+chunk).arrayBuffer());
      const whole=bytes.length-(bytes.length%64);
      for(let offset=0;offset<whole;offset+=64)block(bytes,offset);
      pending=bytes.slice(whole);
    }
    const tail=new Uint8Array(pending.length<56?64:128);
    tail.set(pending);tail[pending.length]=0x80;
    const bits=BigInt(blob.size)*8n,view=new DataView(tail.buffer);
    view.setUint32(tail.length-8,Number(bits>>32n));view.setUint32(tail.length-4,Number(bits&0xffffffffn));
    for(let offset=0;offset<tail.length;offset+=64)block(tail,offset);
    return [...h].map(value=>value.toString(16).padStart(8,'0')).join('');
  }
  function validate(snapshot, blobs) {
    const ids=new Set(),references=[];
    const object=value=>value&&typeof value==='object'&&!Array.isArray(value);
    const id=value=>{if(typeof value!=='string'||!value||ids.has(value))fail('状态包含空标识或重复标识。');ids.add(value);};
    const created=value=>{if(!Number.isSafeInteger(value)||value<0)fail('卡片创建时间无效。');};
    if(!object(snapshot)||snapshot.version!==1||!Array.isArray(snapshot.categories)||!snapshot.categories.length)fail('完整草稿状态缺失或版本无效。');
    for(const c of snapshot.categories) {
      if(!object(c))fail('分类结构无效。');id(c.id);
      if(typeof c.name!=='string'||!Array.isArray(c.pages)||!c.pages.length)fail('分类结构无效。');
      for(const p of c.pages) {
        if(!object(p))fail('页面结构无效。');id(p.id);
        if(!Array.isArray(p.text)||!Array.isArray(p.media))fail('页面卡片结构无效。');
        for(const t of p.text){if(!object(t))fail('文字卡片结构无效。');id(t.id);created(t.created);if(typeof t.text!=='string')fail('文字卡片内容类型无效。');}
        for(const card of p.media) {
          if(!object(card))fail('素材卡片结构无效。');id(card.id);created(card.created);
          if(!['image','video','document'].includes(card.kind)||['name','title','ext','type'].some(key=>typeof card[key]!=='string')||!Number.isSafeInteger(card.size)||card.size<0)fail('素材元数据不完整。');
          const blob=blobs.get(card.id);
          if(!(blob instanceof Blob)||blob.size!==card.size)fail('素材缺失或大小不一致，迁移已停止。');
          references.push(card.id);
        }
      }
      if(!c.pages.some(p=>p.id===c.activePage))fail('当前页面引用无效。');
    }
    if(!snapshot.categories.some(c=>c.id===snapshot.activeCategory))fail('当前分类引用无效。');
    if(references.length!==blobs.size)fail('存在未关联素材，迁移已停止。');
    return references;
  }
  async function openExisting() {
    return new Promise((resolve,reject)=>{
      const request=indexedDB.open('local-draft-box-v1',1);
      request.onupgradeneeded=()=>{request.transaction.abort();reject(new Error('未找到旧版草稿数据库。'));};
      request.onerror=()=>reject(new Error('无法只读打开旧版数据库。'));
      request.onblocked=()=>reject(new Error('旧版数据库被其他窗口占用。'));
      request.onsuccess=()=>resolve(request.result);
    });
  }
  async function proveBinding(token) {
    const binding={name:folder&&typeof folder.name==='string'?folder.name:'',status:'unbound'};
    if(!folder)return binding;
    binding.status='unverified';
    // Never request permission. A name or a copied rootId cannot prove the
    // physical selected target. Only this handle may place the fresh nonce.
    try {
      if(typeof folder.queryPermission!=='function'||await folder.queryPermission({mode:'readwrite'})!=='granted') {
        binding.reason='permission-not-granted';return binding;
      }
      const root=await folder.getDirectoryHandle(DISK_ROOT),file=await (await root.getFileHandle(DISK_MANIFEST)).getFile();
      if(file.size>2*1024*1024)throw new Error('invalid manifest');
      const identity=JSON.parse(await file.text());
      if(identity.format!==DISK_FORMAT||!Array.isArray(identity.files)||typeof identity.rootId!=='string'||!/^[A-Za-z0-9-]{8,80}$/.test(identity.rootId))throw new Error('invalid identity');
      const name='草稿箱迁移凭据.json',format='draftbox-migration-binding-v1';
      try {
        const previousFile=await (await root.getFileHandle(name)).getFile();
        if(previousFile.size>16384)throw new Error('unknown file');
        const previous=JSON.parse(await previousFile.text());
        if(previous.format!==format||previous.rootId!==identity.rootId||typeof previous.token!=='string'||!/^[A-Za-z0-9-]{16,80}$/.test(previous.token))throw new Error('unknown file');
      } catch(error) {if(error.name!=='NotFoundError')throw error;}
      // This is the only allowed directory write: application metadata, never
      // any draft/media or ordinary sync. Protect unrelated name collisions.
      const handle=await root.getFileHandle(name,{create:true}),writer=await handle.createWritable();
      try {await writer.write(JSON.stringify({format,rootId:identity.rootId,token}));await writer.close();}
      catch(error){try{await writer.abort();}catch{}throw error;}
      const confirmation=JSON.parse(await (await handle.getFile()).text());
      if(confirmation.format!==format||confirmation.rootId!==identity.rootId||confirmation.token!==token)throw new Error('proof mismatch');
      return {name:binding.name,status:'proven',rootId:identity.rootId,proof:{format,token}};
    } catch(error) {
      binding.reason='identity-not-proven';return binding;
    }
  }
  try {
    await saveChain;
    await folderChain;
    db=await openExisting();
    db.onversionchange=()=>db.close();
    const tx=db.transaction(['kv','media'],'readonly'),ended=done(tx);
    const values=await Promise.all([req(tx.objectStore('kv').get('state')),req(tx.objectStore('kv').get('folder')),req(tx.objectStore('media').getAll())]);
    await ended;
    state=values[0];folder=values[1]||null;media=new Map();
    if(!Array.isArray(values[2]))fail('素材数据库结构无效。');
    for(const record of values[2]){
      if(!record||typeof record.id!=='string'||!(record.blob instanceof Blob)||media.has(record.id))fail('素材数据库存在无效记录。');
      media.set(record.id,record.blob);
    }
    const snapshot=structuredClone(state),references=validate(snapshot,media);
    if(mode==='retired') {
      ready=true;storeOK=true;render();freezeControls();
      announce('旧版只读 · 请使用原生草稿箱');banner.dataset.status='retired';
      db.close();db=null;return;
    }
    if(mode!=='export'||!/^[A-Za-z0-9-]{16,80}$/.test(legacyMigrationConfig.token))fail('迁移模式无效。');
    if(references.length+1>65535)fail('迁移文件数量超过 ZIP 限制。');
    const estimate=references.reduce((sum,id)=>sum+media.get(id).size+160,0)+new Blob([JSON.stringify(snapshot)]).size+1024+references.length*250;
    if(estimate>0xffffffff)fail('迁移包超过旧版 ZIP 的 4GB 限制。');
    const entries=[],records=[];
    for(const [i,id] of references.entries()) {
      const blob=media.get(id),path='assets/'+String(i+1)+'.bin';
      records.push({id,path,size:blob.size,sha256:await sha256(blob)});
      entries.push({name:path,blob});
    }
    const binding=await proveBinding(legacyMigrationConfig.token);
    const manifest={format:'draftbox-migration-v1',state:snapshot,media:records,binding,export:{token:legacyMigrationConfig.token,exportedAt:new Date().toISOString(),source:'legacy-application-readonly'}};
    entries.unshift({name:'manifest.json',blob:new Blob([JSON.stringify(manifest)],{type:'application/json;charset=utf-8'})});
    const zip=await createZip(entries);
    internalDownloadActive=true;internalDownloadConsumed=false;
    try {download(zip,migrationFilename);} finally {internalDownloadActive=false;}
    announce('迁移包已交给浏览器下载');banner.dataset.status='exported';
    db.close();db=null;
  } catch(error) {
    if(db){db.close();db=null;}
    // Do not print state, filenames or text to a migration log.
    announce('迁移已停止：'+(error.message||'导出失败'),true);
  }
})();
