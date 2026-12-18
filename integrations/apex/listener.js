/* APEX Execute when Page Loads. Set the exact origin. Do not trust postMessage as proof. */
(function(){
  const origin='https://DEMO_HOST';
  const iframe=document.getElementById('utplIdentity');
  if(!iframe)return;
  window.addEventListener('message',async e=>{
    if(e.origin!==origin||e.source!==iframe.contentWindow||e.data?.type!=='UTPL_IDENTITY_RESULT')return;
    const sid=e.data.sessionId;
    if(typeof sid!=='string'||!/^[A-Za-z0-9_-]{32}$/.test(sid))return;
    const el=document.getElementById('utplIdentityStatus');
    try{
      const r=await apex.server.process('VALIDAR_LIVENESS_N8N',{x01:sid},{dataType:'json'});
      el.textContent=r.validado===true?'Demo: coincidencia biometrica basica superada.':('Demo: '+(r.status||r.reason_code||'No validado'));
    }catch{el.textContent='No se pudo consultar el servicio biometrico.';}
  });
})();
