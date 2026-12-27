const drawings={
 bell:'M5 16V10a7 7 0 0 1 14 0v6l2 2H3l2-2M10 21h4',
 settings:'M12 8a4 4 0 1 0 0 8 4 4 0 1 0 0-8M4 7l3-3 3 2h4l3-2 3 3-2 3v4l2 3-3 3-3-2h-4l-3 2-3-3 2-3v-4Z',
 search:'M20 20l-5-5M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0',
 down:'M5 9l7 7 7-7',arrow:'M4 12h16m-6-6 6 6-6 6',back:'M20 12H4m6-6-6 6 6 6',close:'m6 6 12 12M6 18 18 6',
 check:'m5 12 4 4L19 6',plus:'M5 12h14M12 5v14',
 compare:'M5 20V9m7 11V4m7 16v-7',heart:'M12 20 4 12C-1 6 6 0 12 6c6-6 13 0 8 6Z',
 profile:'M19 20a7 6 0 0 0-14 0M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
 adjust:'M4 7h6m4 0h6M4 17h10m4 0h2M14 7a2 2 0 1 0-4 0 2 2 0 1 0 4 0m4 10a2 2 0 1 0-4 0 2 2 0 1 0 4 0',
 sort:'M8 4v16m-4-4 4 4 4-4m4 4V4m-4 4 4-4 4 4',
 tiles:'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
 list:'M4 5h2v2H4zM10 6h10M4 11h2v2H4zM10 12h10M4 17h2v2H4zM10 18h10',
 table:'M3 4h18v16H3zM3 10h18M3 15h18M10 4v16',
 warn:'M12 4 2 20h20zM12 10v4m0 3h.01',dot:'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16M12 11v5m0-8h.01',
 star:'M12 3l3 6 6 1-4.5 4.5 1 6L12 18l-5.5 2.5 1-6L3 10l6-1Z'
};
const icon=(n,fill=false)=>'<svg class="ic" aria-hidden="true" viewBox="0 0 24 24" stroke-width="1.85" stroke-linejoin="round" stroke-linecap="round" stroke="currentColor" fill="'+(fill?'currentColor':'none')+'"><path d="'+drawings[n]+'"/></svg>';
const wordmark='<svg aria-hidden="true" viewBox="0 0 40 40"><rect width="40" height="40" rx="12" fill="#2854d8"/><path d="M10 28v-6m7 6V16m7 12V10" stroke="white" stroke-width="4" stroke-linecap="round"/><circle cx="31" cy="10" r="2.5" fill="#69efbd"/></svg><span>Phone<span>Research</span></span>';
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const money=n=>Number.isFinite(n)?n.toLocaleString('ru-RU',{maximumFractionDigits:2})+' ₴':'Цена неизвестна';
const num=(n,w)=>n+' '+(n%100>=11&&n%100<=14?w[2]:n%10===1?w[0]:n%10>=2&&n%10<=4?w[1]:w[2]);
function btn(k,label,cl='',name='',extra=''){return '<button type="button" data-do="'+k+'" class="'+cl+'" '+(name?'aria-label="'+esc(name)+'" ':'')+extra+'>'+label+'</button>'}
const toggle=(k,label,on,cl='chip',name='')=>btn(k,label,cl+(on?' active':''),name,'aria-pressed="'+!!on+'"');
const select=(k,label,options,active,sym='')=>'<label class="dropdown">'+(sym?icon(sym):'')+'<select aria-label="'+label+'" data-pick="'+k+'">'+options.map(a=>'<option value="'+esc(a[0])+'" '+(String(active)===String(a[0])?'selected':'')+'>'+esc(a[1])+'</option>').join('')+'</select>'+icon('down')+'</label>';
const tint=[
 ['#022244','#2781be','#94eaf5','#bcadff','#64728e'],
 ['#0c3b4f','#1a9996','#b4f3df','#d5f8ff','#94c3b3'],
 ['#331968','#8a66d5','#e1caff','#ffdaed','#c0b3e1'],
 ['#5e181d','#d65533','#ffb685','#ffe8b6','#edba99'],
 ['#092365','#2660db','#8dc4ff','#f5dbb1','#9fa7c4'],
 ['#293695','#8455df','#f1bffd','#9ba7ff','#bfc7d9']
];
let serial=0;
function illustration(v){
 const [base,mid,light,hi,back]=tint[v.art],uid='prp'+(++serial),url=n=>'url(#'+uid+n+')',body=back;
 const lin=(key,colors,x='100%',y='80%')=>'<linearGradient id="'+uid+key+'" x2="'+x+'" y2="'+y+'">'+colors.map((color,k)=>'<stop offset="'+(k/(colors.length-1))+'" stop-color="'+color+'"/>').join('')+'</linearGradient>';
 const lens=(x,y,r)=>'<g transform="translate('+x+' '+y+')"><circle r="'+(r+.7)+'" fill="#0003"/><circle r="'+r+'" fill="'+url('ring')+'"/><circle r="'+(r-1)+'" fill="#161e2c"/><circle r="'+(r*.67)+'" fill="#0f1120" stroke="#425068" stroke-width=".65"/><circle r="'+(r*.46)+'" fill="'+url('glass')+'"/><circle cx="-1.2" cy="-1.6" r="1" fill="#aeeaff" opacity=".6"/></g>';
 const cams=[lens(15,19,7.4)+lens(15,36,7.4)+lens(15,53,7.4),'<rect x="6" y="10" width="29" height="42" rx="14.5" fill="#ffffff4d" stroke="#ffffff99"/>'+lens(20.5,21,9)+lens(20.5,41,9),'<circle cx="32" cy="34" r="23" fill="'+url('ring')+'"/><circle cx="32" cy="34" r="21.9" fill="#253040"/>'+lens(23,26,7.9)+lens(23,42,7.9)+lens(40,33,7.9)];
 const wall=v.art%3===1?'<path d="M0 119C3 83 22 83 20 40S68 12 63 -20L75 99Z" fill="'+url('fold')+'"/><path d="M-5 140C-1 88 50 90 41 44Q36 14 84 5V142Z" fill="'+url('wave')+'"/><path d="M11 139C16 109 65 101 58 66S76 42 81 25L74 150Z" fill="'+url('fold')+'"/>':v.art%3===2?'<ellipse cx="10" cy="45" rx="23" ry="65" transform="rotate(-37 10 45)" fill="'+url('wave')+'"/><ellipse cx="34" cy="84" rx="18" ry="67" transform="rotate(41 34 84)" fill="'+url('fold')+'"/><ellipse cx="58" cy="86" rx="15" ry="47" transform="rotate(38 58 86)" fill="'+url('wave')+'"/>':'<path d="M-4 -3Q67 13 34 63T60 142H-8Z" fill="'+url('fold')+'"/><path d="M-10 29Q52 42 19 86T65 150H-9Z" fill="'+url('wave')+'"/><path d="M83 0Q77 47 42 75T38 155H77Z" fill="'+url('fold')+'"/>';
 return '<svg viewBox="0 0 121 150" aria-hidden="true"><defs>'+lin('case',[body,body,back,body],'90%','55%')+lin('sheen',['#ffffff66','#ffffff00','#13142d2b'])+lin('ring',['#758596','#eef3f7','#707785','#fdfdfd','#8b8f94'])+lin('glass',['#3c5d98','#111320','#243360'])+lin('wall',[hi,light,mid,base],'80%','100%')+lin('wave',[light,hi,mid,base],'90%','30%')+lin('fold',[base,mid,light,hi],'90%','46%')+'<clipPath id="'+uid+'cut"><rect x="2.6" y="2.6" width="59" height="126" rx="8.4"/></clipPath></defs><g transform="translate(4 5)"><rect width="64" height="132" rx="10" fill="'+url('case')+'" stroke="#1a29394d"/><rect x=".7" y=".7" width="62.6" height="130.6" rx="9.5" fill="'+url('sheen')+'" stroke="#ffffff88" stroke-width=".7"/>'+cams[v.art%3]+'<circle cx="'+(v.art%3===1?41:30)+'" cy="'+(v.art%3===2?62:18)+'" r="3" fill="#fff5dc" stroke="#23335526"/><path d="M26 112h9m-7-3h5" stroke="#ffffff83" stroke-linecap="round" stroke-width="1.6"/></g><g transform="translate(51 13)"><rect width="65" height="132" rx="11" fill="'+url('ring')+'" stroke="#243544"/><rect x=".7" y=".7" width="63.4" height="130.4" rx="10" fill="#0a0d12"/><g clip-path="'+url('cut')+'"><rect width="65" height="132" fill="'+url('wall')+'"/>'+wall+'</g><circle cx="32" cy="7.8" r="2.4" fill="#10151e"/><path d="M65.3 28v17m0 6v9" stroke="#4d5e77" stroke-width="1.2"/></g></svg>'
}
export {esc,money,num,icon,btn,select,toggle,wordmark,illustration}
