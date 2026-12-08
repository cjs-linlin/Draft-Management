"""Build a browser exercise page with actual, isolated IndexedDB stores.

The generated page intercepts download only to expose a synthetic ZIP and
verification result for the independent browser tester. Production is unchanged.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import sys
import uuid

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "src"))
from native.migration import make_export_html


def build_page(actual_download=False):
    token = "browser-download-" + uuid.uuid4().hex if actual_download else "browser-fixture-20261208"
    assets = {f"browser-media-{i}": bytes((j * 17 + i) % 256 for j in range(size))
              for i, size in enumerate([0, 55, 56, 64, 128])}
    cards = [{"id": identity, "kind": ["image", "video", "document"][i % 3],
              "name": f"合成素材{i}.bin", "title": f"合成{i}", "ext": "bin", "type": "application/octet-stream",
              "size": len(data), "created": 1234567890000 + i} for i, (identity, data) in enumerate(assets.items())]
    state = {"version": 1, "activeCategory": "browser-cat", "categories": [{"id": "browser-cat", "name": "隔离演练",
              "activePage": "browser-empty-page", "pages": [
                  {"id": "browser-page", "text": [{"id": "browser-text-1", "text": "合成第一卡\n\n卡内空行", "created": 1234567890000},
                      {"id": "browser-text-2", "text": "合成第二卡", "created": 1234567890001}], "media": cards},
                  {"id": "browser-empty-page", "text": [], "media": []}]}]}
    fixture = {"state": state, "assets": [{"id": identity, "base64": base64.b64encode(data).decode(),
                "sha256": hashlib.sha256(data).hexdigest()} for identity, data in assets.items()]}
    encoded = json.dumps(fixture, ensure_ascii=True).replace("<", "\\u003c")
    seed = """<script>
const isolatedFixture=__FIXTURE__;
window.__fixtureReady=new Promise((resolve,reject)=>{
 const request=indexedDB.open('draftbox-native-legacy-export-fixture-v1',1);
 request.onupgradeneeded=()=>{request.result.createObjectStore('kv');request.result.createObjectStore('media',{keyPath:'id'});};
 request.onerror=()=>reject(request.error);
 request.onsuccess=async()=>{const db=request.result;let folder={name:'same-name-fixture'};
  // Exercise real isolated FSA handles when origin-private storage is available.
  // No directory picker, permission request or user filesystem is involved.
  try{const opfs=await navigator.storage.getDirectory();folder=await opfs.getDirectoryHandle('draftbox-native-binding-fixture',{create:true});
   const root=await folder.getDirectoryHandle('草稿箱文件',{create:true}),handle=await root.getFileHandle('草稿箱目录.json',{create:true}),writer=await handle.createWritable();
   await writer.write(JSON.stringify({format:'draftbox-files-v1',rootId:'browser-fixture-root-20261208',files:[]}));await writer.close();
  }catch{}
  const tx=db.transaction(['kv','media'],'readwrite');
  tx.objectStore('kv').clear();tx.objectStore('media').clear();tx.objectStore('kv').put(isolatedFixture.state,'state');tx.objectStore('kv').put(folder,'folder');
  for(const asset of isolatedFixture.assets){const bytes=Uint8Array.from(atob(asset.base64),x=>x.charCodeAt(0));tx.objectStore('media').put({id:asset.id,blob:new Blob([bytes])});}
  tx.oncomplete=()=>{db.close();resolve();};tx.onerror=tx.onabort=()=>reject(tx.error);
 };
});
</script>""".replace("__FIXTURE__", encoded)
    capture = """
download=async function(blob,name){
 try{
  const bytes=new Uint8Array(await blob.arrayBuffer()),entries=new Map();let offset=0;
  while(offset+30<bytes.length){const view=new DataView(bytes.buffer,offset);if(view.getUint32(0,true)!==0x04034b50)break;
   const size=view.getUint32(18,true),length=view.getUint16(26,true),extra=view.getUint16(28,true),start=offset+30+length+extra;
   const entryName=new TextDecoder().decode(bytes.slice(offset+30,offset+30+length));entries.set(entryName,bytes.slice(start,start+size));offset=start+size;
  }
  const manifest=JSON.parse(new TextDecoder().decode(entries.get('manifest.json'))),hashes=[];
  if(JSON.stringify(manifest.state)!==JSON.stringify(isolatedFixture.state))throw new Error('state changed');
  for(const record of manifest.media){const digest=await crypto.subtle.digest('SHA-256',entries.get(record.path));const hash=[...new Uint8Array(digest)].map(x=>x.toString(16).padStart(2,'0')).join('');
   if(hash!==record.sha256||hash!==isolatedFixture.assets.find(x=>x.id===record.id).sha256)throw new Error('hash mismatch');hashes.push({id:record.id,size:record.size,sha256:hash});}
  const result={status:'verified',source:'actual-isolated-indexeddb',filename:name,bytes:bytes.length,media:hashes,stateIdentical:true,selectionPreserved:true,textCards:2,pages:2,binding:manifest.binding,bindingRequiresFreshProof:true};
  const output=document.createElement('pre');output.id='legacyFixtureResult';output.textContent=JSON.stringify(result);document.body.append(output);
  const encoded=document.createElement('textarea');encoded.id='legacyFixturePackage';encoded.hidden=true;encoded.value=btoa(String.fromCharCode(...bytes));document.body.append(encoded);
 }catch(error){const output=document.createElement('pre');output.id='legacyFixtureResult';output.textContent=JSON.stringify({status:'failed',message:error.message});document.body.append(output);}
};
"""
    original_download_observer = """
// This listener is below the document capture guard. A prevented internal click
// never reaches it. The original download() itself is retained, including a.click.
document.body.addEventListener('click',event=>{
 const anchor=event.target;
 if(anchor?.tagName!=='A'||anchor.download!=='__FILENAME__'||!anchor.href.startsWith('blob:'))return;
 const output=document.createElement('pre');output.id='legacyFixtureResult';
 const result={status:'original-download-dispatched',source:'original-download-with-document-capture',filename:anchor.download,isTrusted:event.isTrusted,defaultPrevented:event.defaultPrevented};
 output.textContent=JSON.stringify(result);document.body.append(output);
 setTimeout(()=>{result.defaultPrevented=event.defaultPrevented;output.textContent=JSON.stringify(result);},0);
},true);
""".replace("__FILENAME__", "draftbox-migration-" + token + ".zip")
    original = (PROJECT / "src/index.html").read_text(encoding="utf-8")
    html = make_export_html(original, token)
    html = html.replace("indexedDB.open('local-draft-box-v1',1)", "indexedDB.open('draftbox-native-legacy-export-fixture-v1',1)")
    html = html.replace("/* draftbox-native-migration-v1 */", (original_download_observer if actual_download else capture) + "\n/* draftbox-native-migration-v1 */", 1)
    html = html.replace("    await saveChain;", "    await window.__fixtureReady;\n    await saveChain;", 1)
    html = html.replace("<script>", seed + "\n<script>", 1)
    if actual_download:
        html = html.replace("draftbox-native-legacy-export-fixture-v1", "draftbox-native-legacy-download-fixture-v1")
    output = PROJECT / ("tests/native/test_legacy_export_download.html" if actual_download else "tests/native/test_legacy_export_browser.html")
    output.write_text(html, encoding="utf-8")
    return output


if __name__ == "__main__":
    print(build_page())
    print(build_page(actual_download=True))
