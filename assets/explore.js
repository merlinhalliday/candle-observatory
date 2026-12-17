const $ = id => document.getElementById(id)
const utc = t => new Date(t*1000).toISOString().slice(5,16).replace('T',' ')
const pct = n => (100*n).toFixed(1)+'%'
const cents = n => n == null ? '–' : (100*n).toFixed(2)+'¢'
const money = n => n == null ? '–' : n.toLocaleString('en-US',{maximumSignificantDigits:7})
const score = n => (n<0?'−$':'+$')+Math.abs(n).toFixed(2)
let example=false, board, page=0, params, historyRows=[], version=0

async function get(path, args) {
  const res = await fetch(path+'?'+new URLSearchParams(args),{cache:'no-store'})
  if (!res.ok) throw new Error('Unable to read the archive')
  return res.json()
}
function problem() {
  $('stamp').textContent='Could not load this view. Try Refresh.'
}
async function loadBoard() {
  const token=++version
  params={example:Number(example),symbol:$('symbol').value,hours:$('hours').value,minimum:$('minimum').value,
          order:$('order').value,single:Number($('single').checked),page}
  $('stamp').textContent='Reading completed markets…'
  $('detail').hidden=true
  $('rows').replaceChildren()
  $('cohort').hidden=true
  $('prev').disabled=$('next').disabled=true
  const data=await get('board',params)
  if(token!==version) return
  board=data
  $('stamp').textContent=board.markets ?
    utc(board.first)+' – '+utc(board.end)+' UTC · '+board.markets+' settled markets · '+board.observed+' with first buys · ' +board.accounts.toLocaleString()+' accounts' :
    'No settled markets for this asset yet.'
  $('ranked').textContent=board.total.toLocaleString()+' qualifying accounts'
  $('page').textContent=(page+1)+' / '+Math.max(1,Math.ceil(board.total/6))
  $('prev').disabled=page===0
  $('next').disabled=(page+1)*6>=board.total
  if(!board.rows.length) {
    $('rows').innerHTML='<tr><td colspan="5">Try a lower minimum or longer window.</td></tr>'
    return
  }
  const early=params.order==='early'
  $('cohort').hidden=!early
  $('scoreTitle').textContent=early?'1st / 2nd':'Net score'
  if(early) $('cohort').textContent='Minimum and rank use the first half only. Other columns cover the whole window. Top '+Math.min(10,board.total)+' combined: '+score(board.early)+' then '+score(board.late)+'. '+board.positive+' positive in the second half.'
  for(const row of board.rows) {
    const tr=document.createElement('tr')
    tr.innerHTML='<td><button>'+row.account.slice(0,8)+'</button></td><td>'+row.n+'</td><td>'+
      pct(row.wins/row.n)+'</td><td>'+cents(row.price)+'</td><td class="'+(row.score>=0?'good':'bad')+'">'+(early?score(row.early)+' / '+score(row.score-row.early):score(row.score))+'</td>'
    tr.onclick=()=>select(row,tr).catch(problem)
    $('rows').append(tr)
  }
  await select(board.rows[0],$('rows').firstChild)
}
async function select(row,tr) {
  const token=++version
  for(const el of $('rows').children) el.classList.toggle('selected',el===tr)
  const data=await get('account',{...params,id:row.account,first:board.first,end:board.end,recorded:board.recorded})
  if(token!==version) return
  historyRows=data
  $('detail').hidden=false
  $('who').textContent=params.symbol+' / '+row.account.slice(0,8)
  $('sample').textContent=row.wins+' correct in '+row.n+' markets'
  $('split').textContent='Before '+utc(board.split)+' UTC: '+score(row.early)+' ('+row.early_n+') · After: '+score(row.score-row.early)+' ('+(row.n-row.early_n)+')'
  const span=board.end-board.first
  const stats=[
    ['Win rate',pct(row.wins/row.n)],['Mean entry',cents(row.price)],
    ['Mean delay',row.elapsed.toFixed(0)+'s'],['Net score',score(row.score)],
    ['Coverage',pct(row.n/board.markets)],['Markets / day',span>=86400?(row.n*86400/span).toFixed(1):'Under 1d'],
    ['Both sides',pct(row.both/row.n)],['Per entry',cents(row.score/row.n)]]
  $('metrics').innerHTML=stats.map(([k,v])=>'<div>'+k+'<b>'+v+'</b></div>').join('')
  let total=0
  const y=data.map(([,side,price,,winner])=>total+=Number(side===winner)-price)
  const x=data.map(([t])=>new Date(t*1000).toISOString().slice(0,19))
  const graph=$('chart')
  await Plotly.react(graph,[{x,y,mode:data.length>150?'lines':'lines+markers',
    marker:{size:5},line:{color:'#70f5b6',width:2,shape:'hv'},
    hovertemplate:'%{x|%d %b %H:%M} UTC<br>$%{y:.2f}<extra></extra>'}],
    {paper_bgcolor:'#101225',plot_bgcolor:'#101225',font:{color:'#bcc9e6',size:11},
    title:{text:'Cumulative score · select a point to inspect',font:{size:12},x:0},
    margin:{t:36,b:36,l:51,r:15},xaxis:{type:'date',gridcolor:'#252d45',fixedrange:true},
    yaxis:{tickprefix:'$',gridcolor:'#252d45',zerolinecolor:'#8895bc',fixedrange:true}},
    {displayModeBar:false,responsive:true})
  if(token!==version) return
  graph.removeAllListeners('plotly_click')
  graph.on('plotly_click',event=>{
    $('round').value=event.points[0].pointNumber
    inspect().catch(problem)
  })
  $('round').replaceChildren(...data.map(([t],i)=>new Option(utc(t)+' UTC',i)).reverse())
  await inspect()
}
async function inspect() {
  const token=++version
  const [start,side,price,delay,winner,both]=historyRows[+$('round').value]
  const data=await get('market',{symbol:params.symbol,start})
  if(token!==version) return
  $('result').textContent=side+' at '+cents(price)+' · +'+delay+'s · '+winner+' won · '+
    score(Number(side===winner)-price)+(both?' · bought both sides':'')
  $('minutes').innerHTML=data.minutes.map(([t,up,down,open,close])=>
    '<tr class="'+(Math.floor(delay/60)===(t-start)/60?'selected':'')+'"><td>'+
    utc(t).slice(-5)+'</td><td>'+cents(up)+'</td><td>'+cents(down)+'</td><td>'+
    money(open)+'</td><td>'+money(close)+'</td></tr>').join('')
  $('bar').textContent=data.candle?'5m USD · '+['Open','High','Low','Close','Volume'].map((k,i)=>
    k+' '+money(data.candle[i])).join(' · '):'5m candle unavailable'
}
for(const id of ['symbol','minimum','order','hours','single']) {
  $(id).onchange=()=>{if(id==='symbol'||id==='hours') example=false;page=0; loadBoard().catch(problem)}
}
$('example').onclick=()=>{
  example=true
  $('symbol').value='ETH'
  $('hours').value=24
  $('order').value='early'
  $('minimum').value=25
  $('single').checked=false
  page=0
  loadBoard().catch(problem)
}
$('refresh').onclick=()=>{example=false;page=0; loadBoard().catch(problem)}
$('prev').onclick=()=>{page--; loadBoard().catch(problem)}
$('next').onclick=()=>{page++; loadBoard().catch(problem)}
$('round').onchange=()=>inspect().catch(problem)
loadBoard().catch(problem)
