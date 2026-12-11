#!/usr/bin/env node
// Approved direct Brave Search API client. Never log/read key through model tools.
import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {fileURLToPath} from 'node:url';
const validKey=key=>/^[A-Za-z0-9._+\/=\-]{10,512}$/.test(key);
export function readiness(){
 let credentialReadable=false,credentialFormatAccepted=false,stateWritable=false;
 try{const key=fs.readFileSync('/run/secrets/brave/BRAVE_API_KEY','utf8').trim();credentialReadable=true;credentialFormatAccepted=validKey(key);}catch{}
 try{fs.accessSync('/data/state',fs.constants.W_OK);stateWritable=true;}catch{}
 return {credentialReadable,credentialFormatAccepted,stateWritable,requestSent:false};
}
export function search(query,{execute=spawnSync,readKey=()=>fs.readFileSync('/run/secrets/brave/BRAVE_API_KEY','utf8'),append=entry=>{const d='/data/state/web-search';fs.mkdirSync(d,{recursive:true,mode:0o700});fs.appendFileSync(path.join(d,'usage.jsonl'),JSON.stringify(entry)+'\n',{mode:0o600});}}={}){
 if(typeof query!=='string'||!query.trim()||query.length>400||query.trim().split(/\s+/).length>50)throw Error('Query must contain 1–400 characters and at most 50 words');
 const key=readKey().trim();if(!validKey(key))throw Error('Credential unavailable or invalid');
 const id=randomUUID(),at=new Date().toISOString();
 // Do not retain search terms or credentials in the usage ledger. Record intent before sending.
 append({id,at,event:'attempt',provider:'Brave Search',potentiallyBillable:true});
 const url=new URL('https://api.search.brave.com/res/v1/web/search');url.searchParams.set('q',query);url.searchParams.set('count','5');
 const args=['-q','--config','-','--compressed','--cacert','/etc/ssl/cert.pem','--proto','=https','--max-redirs','0','--connect-timeout','10','--max-time','20','--max-filesize','1048576','-sS','-w','\nBRAVE_HTTP_STATUS:%{http_code}',url.href];
 let result;
 try{
  const r=execute('curl',args,{input:'header = "Accept: application/json"\nheader = "X-Subscription-Token: '+key+'"\n',encoding:'utf8',timeout:23000,maxBuffer:1100000});
  if(r.error||r.status!==0)result={ok:false,reason:r.status===28?'Request timed out; may still be charged':'Bounded request failed; may still be charged'};
  else{
   const marker='\nBRAVE_HTTP_STATUS:',i=r.stdout.lastIndexOf(marker),status=Number(r.stdout.slice(i+marker.length));
   if(i<0||status!==200)result={ok:false,status:i<0?null:status,reason:'Provider returned non-success response; no automatic retry'};
   else{
    const p=JSON.parse(r.stdout.slice(0,i));
    if(!Array.isArray(p.web?.results))result={ok:false,status,reason:'No verified web results array; not a confirmed empty search'};
    else result={ok:true,status,results:p.web.results.slice(0,5).map(x=>{let u;try{u=new URL(x.url)}catch{return null}if(!['http:','https:'].includes(u.protocol)||u.username||u.password)return null;return {title:String(x.title??'').slice(0,500),url:u.href,snippet:String(x.description??'').slice(0,2000),pageRead:false};}).filter(Boolean)};
   }
  }
 }catch{result={ok:false,reason:'Execution or response parsing failed; request may still be charged'};}
 const finishedAt=new Date().toISOString();let ledgerWarning;
 try{append({id,at:finishedAt,event:'outcome',provider:'Brave Search',ok:result.ok,httpStatus:result.status??null,potentiallyBillable:true});}catch{ledgerWarning='Outcome ledger write failed; attempt may still be charged';}
 return {provider:'Brave Search',source:'https://api.search.brave.com/res/v1/web/search',retrievedAt:finishedAt,requestId:id,...result,billingNotice:'One potentially billable Brave Search request attempted. Actual charged amount unavailable; no automatic retry.',...(ledgerWarning?{ledgerWarning}:{})};
}
if(process.argv[1]&&fs.realpathSync(process.argv[1])===fs.realpathSync(fileURLToPath(import.meta.url))){
 try{const r=process.argv[2]==='--check'?readiness():search(process.argv.slice(2).join(' '));console.log(JSON.stringify(r,null,2));if(r.ok===false)process.exitCode=1;}catch{console.error('Search not sent: validation, credential, or pre-request usage-ledger failure. Details withheld.');process.exitCode=1;}
}
