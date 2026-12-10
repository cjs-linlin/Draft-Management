// 从唯一共享母版同步本项目已确认的 S1 设计；不启动选型或接触用户数据。
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
const project=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const source=path.resolve(project,'../../Skills/ui-design/scripts/style-picker/baseline.mjs');
const {baselinePackage}=await import(pathToFileURL(source).href);
const baseline=await baselinePackage(),target=path.join(project,'src/native');
const override='/* 已确认的草稿箱 Pen S1：沿用原字体回退，其他变量继承母版。 */\n:root { --font-sans: "Noto Sans SC", "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; }\n';
const files=[...baseline.files,{path:'theme-override.css',data:Buffer.from(override)}];
const spec={source:'ui-design/03-设计母版',adoption:'existing-approved-design',theme:'S1',design:'design/界面优化-浅色浮岛.md',nativeAdapter:'ui_baseline.py + theme.py + ui_controls.py',cssOrder:baseline.manifest.cssOrder,entry:'ui-kit.css',files:files.map(f=>({path:f.path,sha256:createHash('sha256').update(f.data).digest('hex')}))};
files.push({path:'theme-spec.json',data:Buffer.from(JSON.stringify(spec,null,2)+'\n')});
const check=process.argv.includes('--check');
for(const file of files){
 const destination=path.join(target,...file.path.split('/'));
 if(check){if(!(await readFile(destination)).equals(file.data))throw Error('基线不一致：'+file.path);}
 else{await mkdir(path.dirname(destination),{recursive:true});await writeFile(destination,file.data);}
}
console.log(check?'项目基线与母版一致':'已同步完整基线：'+target);
console.log('CSS 引入顺序：'+spec.cssOrder.join(' → '));
