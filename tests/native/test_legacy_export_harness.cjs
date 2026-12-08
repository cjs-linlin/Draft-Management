// Synthetic application closure for Node. ZIP implementation comes from the
// real legacy HTML. No browser profile, desktop window or real draft is used.
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const input=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const html=fs.readFileSync(input.source,'utf8');
const script=fs.readFileSync(input.script,'utf8');
const zipLines=html.split(/\r?\n/).filter(line=>line.startsWith('const encoder=')||line.startsWith('async function crc32(')||line.startsWith('async function createZip(')).join('\n');
if(!zipLines.includes('async function createZip('))throw new Error('legacy ZIP not found');
const observed={transactions:[],permissionCalls:0,permissionQueries:0,folderReads:0,proofWrites:0,writes:0,rendered:false,downloads:0};
const elements=[];
const listeners=[],objectURLs=new Map(),pendingDownloads=[];
const dispatchClick=(element,isTrusted=false)=>{
 const event={type:'click',target:element,isTrusted,defaultPrevented:false,stopped:false,
  preventDefault(){this.defaultPrevented=true;},stopImmediatePropagation(){this.stopped=true;}};
 for(const listener of listeners.filter(item=>item.type==='click'&&item.capture)){
  listener.callback(event);if(event.stopped)break;
 }
 return event;
};
const document={
  body:{append(element){elements.push(element);}},
  createElement(tag){return {tagName:tag.toUpperCase(),style:{},dataset:{},setAttribute(){},textContent:'',
   click(){
    if(input.clickProbes){
     observed.clickProbes=[];
     const probes=[['button',{tagName:'BUTTON',download:this.download,href:this.href},false],
       ['wrong-filename',{tagName:'A',download:'unrelated.zip',href:this.href},false],
       ['not-blob',{tagName:'A',download:this.download,href:'file:///unrelated'},false],
       ['trusted-click',this,true]];
     for(const [kind,target,trusted] of probes)observed.clickProbes.push({kind,prevented:dispatchClick(target,trusted).defaultPrevented});
    }
    const event=dispatchClick(this);
    observed.originalAnchorClickPrevented=event.defaultPrevented;
    if(!event.defaultPrevented){
     const blob=objectURLs.get(this.href);if(!blob)throw new Error('missing original object URL');
     observed.downloads++;observed.filename=this.download;observed.originalDefaultActions=(observed.originalDefaultActions||0)+1;
     pendingDownloads.push(blob.arrayBuffer().then(buffer=>fs.writeFileSync(input.output,Buffer.from(buffer))));
    }
    if(input.clickProbes){
     observed.secondClickPrevented=dispatchClick(this).defaultPrevented;
     setTimeout(()=>{observed.lateClickPrevented=dispatchClick(this).defaultPrevented;},0);
    }
   },remove(){this.removed=true;}};},
  addEventListener(type,callback,capture=false){listeners.push({type,callback,capture});},querySelectorAll(){return [];}
};
const records=input.media.map(item=>({id:item.id,blob:item.oversized?new(class extends Blob{get size(){return 0x100000000;}})([]):new Blob([Buffer.from(item.base64,'base64')])}));
const values={state:input.state,folder:input.binding||null};
if(input.folderFixture&&values.folder){
 const fixture=input.folderFixture;
 let receipt=fixture.existingProof===undefined?null:JSON.stringify(fixture.existingProof);
 const notFound=()=>Object.assign(new Error('missing'),{name:'NotFoundError'});
 const root={async getFileHandle(name,options={}){
  observed.folderReads++;
  if(name==='草稿箱目录.json')return {async getFile(){return new Blob([JSON.stringify({format:'draftbox-files-v1',rootId:fixture.rootId,files:[]})]);}};
  if(name!=='草稿箱迁移凭据.json')throw new Error('unexpected path');
  if(receipt===null&&!options.create)throw notFound();
  return {async getFile(){if(receipt===null)throw notFound();return new Blob([receipt]);},async createWritable(){return {
    async write(value){if(fixture.writeFails)throw new Error('synthetic failure');receipt=value;},
    async close(){observed.proofWrites++;observed.bindingProof=JSON.parse(receipt);},async abort(){}
  };}};
 }};
 values.folder.queryPermission=async()=>{observed.permissionQueries++;return fixture.permission;};
 values.folder.requestPermission=async()=>{observed.permissionCalls++;throw new Error('forbidden permission request');};
 values.folder.getDirectoryHandle=async()=>{if(fixture.permission!=='granted')throw new Error('forbidden read');observed.folderReads++;return root;};
}
const database={
  transaction(stores,mode){observed.transactions.push(mode);return {objectStore(name){return {get(key){return {value:values[key]};},getAll(){return {value:records};}};}};},close(){}
};
const indexedDB={open(){const request={};setTimeout(()=>{if(input.noDatabase){request.transaction={abort(){}};request.onupgradeneeded();}else{request.result=database;request.onsuccess();}},0);return request;}};
const download=async(blob,name)=>{
  observed.downloads++;
  observed.filename=name;
  fs.writeFileSync(input.output,Buffer.from(await blob.arrayBuffer()));
};
const urlAPI={createObjectURL(blob){const url='blob:legacy-download-'+objectURLs.size;objectURLs.set(url,blob);return url;},revokeObjectURL(url){objectURLs.delete(url);}};
const browserSetTimeout=(callback,delay)=>{const timer=setTimeout(callback,delay);if(delay>15000)timer.unref();return timer;};
const context={document,indexedDB,Blob,TextEncoder,Uint8Array,Uint32Array,DataView,BigInt,Map,Set,Error,Promise,JSON,Date,Number,String,Array,Object,structuredClone,clearTimeout,setTimeout:browserSetTimeout,URL:urlAPI,legacyMigrationConfig:input.config,download,observed};
const originalDownload=input.originalDownload?html.split(/\r?\n/).find(line=>line.startsWith('function download(blob,name)')):'';
if(input.originalDownload&&!originalDownload)throw new Error('original download not found');
const source=`let state=null,db=null,ready=false,storeOK=false,saveChain=Promise.resolve(),folder=null,folderTimer=null,folderChain=Promise.resolve(),folderRevision=0,media=new Map();
const DISK_ROOT='草稿箱文件',DISK_MANIFEST='草稿箱目录.json',DISK_FORMAT='draftbox-files-v1';
const req=request=>Promise.resolve(request.value),done=()=>Promise.resolve();
function persist(){observed.writes++;} function storeFolder(){observed.writes++;}
function syncDisk(){observed.writes++;} function diskWrite(){observed.writes++;}
function chooseFolder(){observed.permissionCalls++;} function scheduleFolder(){observed.writes++;}
function queueFolder(){observed.writes++;} function restoreFolderOnEdit(){observed.permissionCalls++;}
function ensureFolderPermission(){observed.permissionCalls++;}
function render(){observed.rendered=true;}
${zipLines}\n${originalDownload}\n${script}`;
vm.runInNewContext(source,context,{timeout:10000});
const started=Date.now();
const timer=setInterval(()=>{
  const banner=elements.find(element=>element.id==='nativeMigrationStatus');
  if(banner&&['failed','exported','retired'].includes(banner.dataset.status)){
    clearInterval(timer);
    // download() awaits one arrayBuffer microtask before the observer completes.
    setTimeout(async()=>{await Promise.all(pendingDownloads);process.stdout.write(JSON.stringify({...observed,status:banner.dataset.status,message:banner.textContent}));},10);
  }else if(Date.now()-started>15000){clearInterval(timer);throw new Error('export timeout');}
},10);
