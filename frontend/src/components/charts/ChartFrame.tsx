import { useCallback, useEffect, useLayoutEffect, useRef, useState, type DragEvent, type ReactNode } from 'react';
import { ArrowLeft, ArrowRight, Maximize2, Minimize2 } from 'lucide-react';
import { useInView } from '../../hooks/useInView';
import type { DashboardChartConfig } from '../../util/dynamicCharts';
import { clampPlotHeight, plotHeight } from '../../util/chartSize';
import CoffeeLoader from '../ui/CoffeeLoader';

const DRAG_TYPE='application/x-grid-chart';
const STEP=40;

/**
 * One added chart: moved by dragging its title bar (or with the arrow buttons), widened at its lower right corner and
 * made taller or lower with the bar under it. The card is as high as its content: nothing scrolls inside it.
 */
export default function ChartFrame({ chart, onResize, onMove, resizableHeight, children }: {
  chart:DashboardChartConfig; onResize:(size:{width?:number;plotHeight?:number})=>void;
  onMove:(id:string,before?:string,direction?:number)=>void;
  /** False for charts that set their own height. */
  resizableHeight:boolean; children:ReactNode;
}) {
  const frame=useRef<HTMLDivElement>(null);
  const [inViewRef,inView]=useInView({rootMargin:'400px'});
  const attach=useCallback((node:HTMLDivElement|null)=>{frame.current=node;inViewRef(node);},[inViewRef]);
  const startWidth=useRef<number|null>(null);
  const grip=useRef<{y:number;height:number}|null>(null);
  const [preview,setPreview]=useState<number|null>(null);
  const [dragged,setDragged]=useState(false);
  const [target,setTarget]=useState(false);
  const [fullscreen,setFullscreen]=useState(false);
  const previousBox=useRef<DOMRect|null>(null);
  useLayoutEffect(()=>{
    const node=frame.current;if(!node)return;const before=previousBox.current,next=node.getBoundingClientRect();previousBox.current=next;
    if(!before||fullscreen||dragged||window.matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    const x=before.left-next.left,y=before.top-next.top;
    if(Math.abs(x)+Math.abs(y)>2){const animation=node.animate([{transform:`translate3d(${x}px,${y}px,0)`},{transform:'translate3d(0,0,0)'}],{duration:300,easing:'cubic-bezier(.2,.8,.2,1)'});return()=>animation.cancel();}
  });
  useEffect(()=>{if(!fullscreen)return;const close=(event:KeyboardEvent)=>{if(event.key==='Escape')setFullscreen(false);};window.addEventListener('keydown',close);return()=>window.removeEventListener('keydown',close);},[fullscreen]);
  useEffect(()=>{
    const finish=()=>{const node=frame.current;if(node&&startWidth.current!==null&&Math.abs(node.offsetWidth-startWidth.current)>3)onResize({width:node.offsetWidth});startWidth.current=null;};
    window.addEventListener('pointerup',finish);
    return()=>window.removeEventListener('pointerup',finish);
  },[onResize]);
  const carriesChart=(e:DragEvent)=>e.dataTransfer.types.includes(DRAG_TYPE);
  const height=plotHeight(chart.config.plotHeight);
  return <div ref={attach} data-chart-id={chart.id} className={`custom-chart-frame${dragged?' is-dragged':''}${target&&!dragged?' is-target':''}${fullscreen?' is-fullscreen':''}`}
    style={{width:chart.config.width??'100%'}}
    onDragOver={e=>{if(carriesChart(e)){e.preventDefault();setTarget(true);}}}
    onDragLeave={e=>{if(!e.currentTarget.contains(e.relatedTarget as Node|null))setTarget(false);}}
    onDrop={e=>{setTarget(false);const id=e.dataTransfer.getData(DRAG_TYPE);if(id){e.preventDefault();onMove(id,chart.id);}}}
    onPointerDown={()=>{startWidth.current=frame.current?.offsetWidth??null;}}
  >
    <div className="chart-frame-handle" draggable title="Diagramm an eine andere Stelle ziehen"
      onDragStart={e=>{e.dataTransfer.setData(DRAG_TYPE,chart.id);e.dataTransfer.effectAllowed='move';if(frame.current)e.dataTransfer.setDragImage(frame.current,24,12);setDragged(true);}}
      onDragEnd={()=>{setDragged(false);setTarget(false);}}>
      <button type="button" aria-label="Diagramm verschieben" title="Ziehen oder Alt + Pfeiltasten"
        onKeyDown={e=>{if(!e.altKey||!e.key.startsWith('Arrow'))return;e.preventDefault();onMove(chart.id,undefined,e.key==='ArrowUp'||e.key==='ArrowLeft'?-1:1);}}>⠿ Verschieben</button>
      <span className="chart-frame-handle__hint">Breite: untere rechte Ecke{resizableHeight?' · Höhe: Leiste unten':''}</span>
      <span className="chart-frame-handle__moves">
        <button type="button" aria-label={fullscreen?'Diagramm-Vollbild schließen':'Diagramm im Vollbild'} aria-pressed={fullscreen} onClick={()=>setFullscreen(old=>!old)}>{fullscreen?<Minimize2 size={14}/>:<Maximize2 size={14}/>}</button>
        {chart.config.width!==undefined&&<button type="button" title="Volle Breite" onClick={()=>onResize({width:undefined})}>Volle Breite</button>}
        <button type="button" aria-label="Diagramm nach vorne verschieben" title="Nach vorne" onClick={()=>onMove(chart.id,undefined,-1)}><ArrowLeft size={14}/></button>
        <button type="button" aria-label="Diagramm nach hinten verschieben" title="Nach hinten" onClick={()=>onMove(chart.id,undefined,1)}><ArrowRight size={14}/></button>
      </span>
    </div>
    <div className="chart-frame-content">{inView?children:<CoffeeLoader minHeight={height} label="Diagramm wird bei Sichtbarkeit geladen." />}</div>
    {resizableHeight&&<div className="chart-frame-grip" role="separator" aria-orientation="horizontal" tabIndex={0}
      aria-label="Diagrammhöhe ändern" aria-valuenow={preview??height} title="Ziehen oder Pfeil hoch/runter"
      onPointerDown={e=>{e.stopPropagation();e.currentTarget.setPointerCapture(e.pointerId);grip.current={y:e.clientY,height};setPreview(height);}}
      onPointerMove={e=>{if(grip.current)setPreview(clampPlotHeight(grip.current.height+e.clientY-grip.current.y));}}
      onPointerUp={()=>{if(grip.current&&preview!==null&&preview!==grip.current.height)onResize({plotHeight:preview});grip.current=null;setPreview(null);}}
      onPointerCancel={()=>{grip.current=null;setPreview(null);}}
      onKeyDown={e=>{if(e.key!=='ArrowUp'&&e.key!=='ArrowDown')return;e.preventDefault();onResize({plotHeight:clampPlotHeight(height+(e.key==='ArrowDown'?STEP:-STEP))});}}
    >{preview===null?'═':`${preview} px`}</div>}
  </div>;
}
