'use strict';
const role=document.getElementById('id_role'), category=document.getElementById('id_institution_kind'), title=document.getElementById('id_designation');
if(role&&category&&title){
 const originals={category:Array.from(category.querySelectorAll('optgroup')).map(g=>g.cloneNode(true)),title:Array.from(title.querySelectorAll('optgroup')).map(g=>g.cloneNode(true))};
 const fill=(field,groups,filter)=>{
  const old=field.value;field.replaceChildren();
  const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent='Select the applicable option';field.append(placeholder);
  for(const g of groups)if(g.label===role.value)for(const o of Array.from(g.querySelectorAll('option')))if(filter(o.value))field.append(o.cloneNode(true));
  if(Array.from(field.options).some(o=>o.value===old))field.value=old;else field.value='';
 };
 const titles=()=>fill(title,originals.title,()=>true);
 const update=()=>{fill(category,originals.category,()=>true);titles()};
 role.addEventListener('change',update);category.addEventListener('change',titles);update();
}
