export type Box={x:number;y:number;width:number;height:number;text:string};
export type Sample={digest:string;text:string;partial:boolean;name:string;file:File;geometry:Box[][];methods:string[]};
export type Hit={value:string;page:number;label?:string;parts?:string[]};
export type Page={image:string;words:Box[]};
const norm=(s:string)=>s.normalize('NFKD').toLowerCase().replace(/[\u0300-\u036f\s]/g,'');
export function locate(boxes:Box[],value:string){
 const needle=norm(value);
 if(!needle)return [];
 const found:Box[][]=[];
 for(let i=0;i<boxes.length;i++){
  const first=boxes[i];
  const start=norm(first.text);
  if(!start)continue;
  if(start===needle || (needle.length>=3 && start.includes(needle))){
   found.push([first]);continue;
  }
  if(!needle.startsWith(start))continue;
  let part=start;
  for(let j=i+1;j<Math.min(i+40,boxes.length);j++){
   part+=norm(boxes[j].text);
   if(part===needle){found.push(boxes.slice(i,j+1));break;}
   if(!needle.startsWith(part))break;
  }
 }
 const exact=found.filter(group=>group.map(b=>norm(b.text)).join('')===needle);
 return exact.length?exact:found;
}
export function regions(page:Page,lines:Box[],hit:Hit):Box[]{
 if(hit.parts?.length){
  return hit.parts.flatMap(text=>regions(page,lines,{value:text,page:hit.page}));
 }
 for(const boxes of [page.words,lines]){
  const matches=locate(boxes,hit.value);
  if(matches.length===1)return matches[0];
  if(matches.length>1&&hit.label){
   const labels=locate(boxes,hit.label);
   if(labels.length===1){
    const same=matches.filter(group=>group.every(b=>labels[0].includes(b)));
    if(same.length===1)return same[0];
   }
  }
 }
 return [];
}
