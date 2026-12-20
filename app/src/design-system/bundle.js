/* @ds-bundle: {"format":4,"namespace":"SongBridge","components":[{"name":"Logo"},{"name":"Icon"},{"name":"Button"},{"name":"TextField"},{"name":"Tabs"},{"name":"StatusBadge"},{"name":"SectionTag"},{"name":"ServiceRow"},{"name":"SlideCard"},{"name":"ConnectionBar"},{"name":"Sidebar"}]} */
(function(){
var R=window.React,h=R.createElement;
function cx(){return Array.prototype.filter.call(arguments,Boolean).join(' ');}
function rest(p,drop){var o={};for(var k in p)if(drop.indexOf(k)<0)o[k]=p[k];return o;}
var P={
music:'M9 18V6l10-2v12M9 18a2.5 2.5 0 1 1-5 0a2.5 2.5 0 0 1 5 0M19 16a2.5 2.5 0 1 1-5 0a2.5 2.5 0 0 1 5 0',
list:'M4 6h16M4 12h16M4 18h10',
slides:'M4 5h16v11H4zM9 20h6',
sync:'M5 10a7 7 0 0 1 12.5-3L20 9.500M20 4.500v5h-5M19 14a7 7 0 0 1-12.500 3L4 14.500M4 19.500v-5h5',
search:'M17 11a6 6 0 1 1-12 0a6 6 0 0 1 12 0M15.500 15.500L20 20',
plus:'M12 5v14M5 12h14',
check:'M5 12.500l4.500 4.500L19 7.500',
alert:'M12 4L21 19.500H3zM12 10v4M12 16.800v.2',
close:'M6 6l12 12M18 6L6 18',
edit:'M4 20l1-4L16 5l3 3L8 19zM14 7l3 3',
text:'M5 7V5h14v2M12 5v14M9.500 19h5',
media:'M8 5.500v13l11-6.500z',
settings:'M4 7h9M17 7h3M4 17h3M11 17h9M17 7a2 2 0 1 1-4 0a2 2 0 0 1 4 0M11 17a2 2 0 1 1-4 0a2 2 0 0 1 4 0'};
function Icon(p){return h('svg',Object.assign({width:p.size||20,height:p.size||20,viewBox:'0 0 24 24',fill:'none',stroke:'currentColor',strokeWidth:1.75,strokeLinecap:'round',strokeLinejoin:'round',className:'sb-icon'},p.label?{role:'img','aria-label':p.label}:{'aria-hidden':true}),h('path',{d:P[p.name]||''}));}
function Logo(p){var s=p.size||40,sm=s<32,acc=p.mono?'sb-fill-ink':'sb-fill-accent';
var mark=h('svg',Object.assign({width:s,height:s,viewBox:sm?'0 0 24 24':'0 0 96 96'},p.wordmark?{'aria-hidden':true}:{role:'img','aria-label':'SongBridge'}),
sm?h('rect',{className:acc,x:3,y:3,width:18,height:5,rx:1}):h('rect',{className:acc,x:12,y:14,width:72,height:13,rx:3}),
h('path',{className:'sb-fill-ink',d:sm?'M4 10H20A1 1 0 0 1 21 11V20A1 1 0 0 1 20 21H17V20A5 5 0 0 0 7 20V21H4A1 1 0 0 1 3 20V11A1 1 0 0 1 4 10Z':'M15 33H81A3 3 0 0 1 84 36V43A3 3 0 0 1 81 46H15A3 3 0 0 1 12 43V36A3 3 0 0 1 15 33ZM15 52H33.34A24 24 0 0 0 24.76 65H15A3 3 0 0 1 12 62V55A3 3 0 0 1 15 52ZM81 52H62.66A24 24 0 0 1 71.24 65H81A3 3 0 0 0 84 62V55A3 3 0 0 0 81 52ZM15 71H24V84H15A3 3 0 0 1 12 81V74A3 3 0 0 1 15 71ZM81 71H72V84H81A3 3 0 0 0 84 81V74A3 3 0 0 0 81 71Z'}));
return p.wordmark?h('span',{className:'sb-logo',style:{gap:s*.2}},mark,h('span',{className:'sb-word',style:{fontSize:s*.62}},'SongBridge')):mark;}
function Button(p){var v=p.variant||'secondary';return h('button',Object.assign({type:'button'},rest(p,['variant','icon','children','className']),{className:cx('sb-btn','sb-btn-'+v,!p.children&&'sb-btn-icon',p.className)}),p.icon&&h(Icon,{name:p.icon,size:18}),p.children);}
function TextField(p){var id=R.useId(),d=p.error||p.hint,c={id:id,className:cx('sb-input',p.mono&&'sb-mono',p.error&&'is-error'),'aria-invalid':p.error?true:undefined,'aria-describedby':d?id+'d':undefined};
return h('div',{className:'sb-field'},h('label',{className:'sb-label',htmlFor:id},p.label),h(p.multiline?'textarea':'input',Object.assign({rows:p.multiline?6:undefined},rest(p,['label','hint','error','mono','multiline']),c)),d&&h('div',{id:id+'d',className:cx('sb-hint',p.error&&'is-error')},p.error&&h(Icon,{name:'alert',size:16}),d));}
function Tabs(p){var refs=R.useRef([]);function key(e,i){var n=e.key==='ArrowRight'?i+1:e.key==='ArrowLeft'?i-1:-9;if(n===-9)return;e.preventDefault();n=(n+p.items.length)%p.items.length;p.onChange&&p.onChange(p.items[n].id);refs.current[n]&&refs.current[n].focus();}
return h('div',{className:'sb-tabs',role:'tablist','aria-label':p.label},p.items.map(function(t,i){var on=t.id===p.value;return h('button',{key:t.id,ref:function(n){refs.current[i]=n;},type:'button',role:'tab','aria-selected':on,tabIndex:on?0:-1,className:'sb-tab',onClick:function(){p.onChange&&p.onChange(t.id);},onKeyDown:function(e){key(e,i);}},t.label);}));}
var ST={synced:['Synchron','check'],changed:['Geändert','edit'],missing:['Fehlt','alert'],live:['Live',null]};
function StatusBadge(p){var s=ST[p.status]||ST.synced;return h('span',{className:'sb-badge is-'+p.status},s[1]?h(Icon,{name:s[1],size:14}):h('span',{className:'sb-bar','aria-hidden':true}),p.children||s[0]);}
function SectionTag(p){return h('abbr',{className:cx('sb-tag',p.active&&'is-active'),title:p.title},p.children);}
var KI={song:'music',text:'text',media:'media'};
function ServiceRow(p){return h('button',{type:'button',className:cx('sb-row',p.live&&'is-live',p.selected&&'is-selected'),'aria-pressed':!!p.selected,onClick:p.onSelect},
h('span',{className:'sb-row-time'},p.time),h(Icon,{name:KI[p.kind]||'text',size:18}),
h('span',{className:'sb-row-main'},h('span',{className:'sb-row-title'},p.title),p.meta&&h('span',{className:'sb-row-meta'},p.meta)),
p.sections&&h('span',{className:'sb-row-tags'},p.sections.map(function(s,i){return h(SectionTag,{key:i},s);})),
h('span',{className:'sb-row-status'},(p.live||p.status)&&h(StatusBadge,{status:p.live?'live':p.status})));}
function SlideCard(p){return h('button',{type:'button',className:cx('sb-slide',p.live&&'is-live',p.size==='large'&&'is-large'),'aria-pressed':!!p.live,onClick:p.onSelect},
h('span',{className:'sb-stage'},h('span',{className:'sb-lyric'},p.text),p.translation&&h('span',{className:'sb-lyric-2'},p.translation)),
h('span',{className:'sb-slide-foot'},p.section&&h(SectionTag,{title:p.sectionTitle,active:p.live},p.section),h('span',null,p.sectionTitle),p.live&&h(StatusBadge,{status:'live'})));}
function End(p){return h('div',{className:'sb-end'},h('span',{className:'sb-row-title'},p.name),h('span',{className:cx('sb-end-state',!p.ok&&'is-off')},h(Icon,{name:p.ok?'check':'alert',size:14}),p.detail||(p.ok?'Verbunden':'Nicht verbunden')));}
function ConnectionBar(p){var s=p.source||{},t=p.target||{};return h('section',{className:'sb-conn','aria-label':'Verbindung'},h(End,{name:s.name||'ChurchTools',ok:s.connected,detail:s.detail}),h('span',{className:cx('sb-line',!s.connected&&'is-off'),'aria-hidden':true}),h(Logo,{size:40}),h('span',{className:cx('sb-line',!t.connected&&'is-off'),'aria-hidden':true}),h(End,{name:t.name||'ProPresenter',ok:t.connected,detail:t.detail}));}
function Sidebar(p){return h('nav',{className:'sb-side','aria-label':'Hauptnavigation'},h('div',{className:'sb-side-logo'},h(Logo,{size:32,wordmark:true})),h('ul',null,p.items.map(function(i){return h('li',{key:i.id},h('button',{type:'button',className:'sb-nav','aria-current':i.id===p.value?'page':undefined,onClick:function(){p.onChange&&p.onChange(i.id);}},h(Icon,{name:i.icon,size:18}),i.label));})),p.footer&&h('div',{className:'sb-side-foot'},p.footer));}
window.SongBridge={Logo:Logo,Icon:Icon,Button:Button,TextField:TextField,Tabs:Tabs,StatusBadge:StatusBadge,SectionTag:SectionTag,ServiceRow:ServiceRow,SlideCard:SlideCard,ConnectionBar:ConnectionBar,Sidebar:Sidebar};
})();
