function fmt(tz){return new Intl.DateTimeFormat('en-US',{hour:'numeric',minute:'2-digit',second:'2-digit',hour12:true,timeZone:tz}).format(new Date())}
function tick(){
  const now=new Date();
  const local=document.getElementById('localClock');
  const date=document.getElementById('localDate');
  if(local) local.textContent=new Intl.DateTimeFormat('en-US',{hour:'numeric',minute:'2-digit',second:'2-digit',hour12:true}).format(now);
  if(date) date.textContent=new Intl.DateTimeFormat('en-US',{weekday:'long',month:'long',day:'numeric',year:'numeric'}).format(now);
  const ids={nyClock:'America/New_York',utcClock:'UTC',ldnClock:'Europe/London',tokyoClock:'Asia/Tokyo'};
  Object.entries(ids).forEach(([id,tz])=>{const el=document.getElementById(id); if(el) el.textContent=fmt(tz);});
}
setInterval(tick,1000);tick();

const revealBtn=document.getElementById('revealIpBtn');
if(revealBtn){
  revealBtn.addEventListener('click',async()=>{
    const password=document.getElementById('ipPassword').value;
    const message=document.getElementById('ipMessage');
    try{
      const res=await fetch('/api/reveal-ip',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password})});
      const data=await res.json();
      if(data.ok){document.getElementById('hiddenIp').textContent=data.ip; message.textContent='IP revealed for admin use.';}
      else{message.textContent=data.error||'Incorrect password.';}
    }catch(e){message.textContent='Unable to verify password.';}
  });
}
