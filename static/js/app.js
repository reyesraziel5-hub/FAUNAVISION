async function startLiveRefresh(){
  const recent = document.getElementById('recentEvents');
  const state = document.getElementById('engineState');
  const animal = document.getElementById('engineAnimal');
  const confidence = document.getElementById('engineConfidence');
  const liveLabel = document.getElementById('liveLabel');

  async function refresh(){
    try{
      const [recordsResponse, statusResponse] = await Promise.all([
        fetch('/api/registros', {cache: 'no-store'}),
        fetch('/api/estado', {cache: 'no-store'})
      ]);

      const rows = await recordsResponse.json();
      const status = await statusResponse.json();

      if(recent){
        recent.innerHTML = rows.slice(0,5).map(r =>
          `<article><strong>${r.animal || 'Sin dato'}</strong><span>${r.fecha || ''} · ${r.hora || ''} · confianza ${Number(r.confianza || 0).toFixed(2)}</span></article>`
        ).join('') || '<p class="empty">Sin eventos por el momento.</p>';
      }

      if(state) state.textContent = status.estado || 'Sin información';
      if(animal) animal.textContent = status.animal || 'Sin detección';
      if(confidence) confidence.textContent = Number(status.confianza || 0).toFixed(2);
      if(liveLabel){
        liveLabel.textContent = status.activo ? 'En vivo' : 'Detenido';
        liveLabel.classList.toggle('offline', !status.activo);
      }
    }catch(e){
      if(state) state.textContent = 'Sin conexión con la Raspberry';
      if(liveLabel){
        liveLabel.textContent = 'Sin conexión';
        liveLabel.classList.add('offline');
      }
    }
  }

  refresh();
  setInterval(refresh, 4000);
}

async function refreshStats(){
  try{
    const res = await fetch('/api/resumen', {cache: 'no-store'});
    const data = await res.json();
    document.querySelectorAll('[data-stat="total"]').forEach(e=>e.textContent=data.total);
    document.querySelectorAll('[data-stat="animal"]').forEach(e=>e.textContent=data.animal_mas_detectado);
    document.querySelectorAll('[data-stat="confianza"]').forEach(e=>e.textContent=data.confianza_promedio);
  }catch(e){}
}

if(document.querySelector('.auto-refresh-stats')){
  setInterval(refreshStats, 4000);
}
