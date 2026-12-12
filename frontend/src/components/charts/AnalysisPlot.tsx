import { useMemo, useState } from 'react';
import * as echarts from 'echarts/core';
import { LineChart, BarChart, ScatterChart, HeatmapChart, CustomChart } from 'echarts/charts';
import { GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, VisualMapComponent, CalendarComponent, MarkLineComponent, MarkAreaComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import type { EChartsCoreOption } from 'echarts/core';
import type { ChartPanel, ChartRow } from '../../api/chartAnalysis';
import type { DynamicChartConfig } from '../../util/dynamicCharts';
import { escapeHtml, withAlpha } from '../../util/across/acrossColors';
import { useChartTheme } from '../../hooks/useChartTheme';
import ReactECharts from './ReactECharts';
import { plotHeight } from '../../util/chartSize';

echarts.use([LineChart,BarChart,ScatterChart,HeatmapChart,CustomChart,GridComponent,TooltipComponent,LegendComponent,
  DataZoomComponent,VisualMapComponent,CalendarComponent,MarkLineComponent,MarkAreaComponent,CanvasRenderer]);

const number=(v: unknown) => typeof v==='number'&&Number.isFinite(v) ? v : null;
const text=(v: unknown) => String(v ?? '');
const label=(r:ChartRow) => text(r.label ?? r.element_name ?? r.group ?? 'Results');
const values=(v:unknown): number[][] => Array.isArray(v) ? v as number[][] : [];
const fmt=(v:unknown) => typeof v==='number' ? v.toLocaleString('de-DE',{maximumFractionDigits:3}) : v===null?'unbekannt':String(v??'');
type RenderApi = { coord: (v:(number|string)[])=>number[]; size:(v:number[])=>number[] };

export default function AnalysisPlot({ panel, config, onPick }: { panel: ChartPanel; config: DynamicChartConfig; onPick: (row: ChartRow)=>void }) {
  const theme=useChartTheme();
  const years=useMemo(()=>[...new Set(panel.rows.map(r=>text(r.day).slice(0,4)).filter(Boolean))].sort(),[panel.rows]);
  const [selectedYear,setSelectedYear]=useState('');
  const year=useMemo(()=>years.includes(selectedYear)?selectedYear:years[0]??'', [selectedYear,years]);
  const option=useMemo(()=>{
    const found=panel.kind==='calendar'?panel.rows.filter(r=>text(r.day).startsWith(year)):panel.rows;
    const names=[...new Set(found.map(label))];
    const groups=[...new Set(found.map(r=>text(r.group ?? r.label ?? 'Results')))];
    const base:Record<string,unknown>={backgroundColor:'transparent',color:theme.palette,textStyle:{color:theme.text},
      tooltip:{trigger:'item',backgroundColor:theme.tooltipBg,borderColor:theme.tooltipBorder,textStyle:{color:theme.text},
        formatter:(p:{dataIndex:number;data?:{meta?:ChartRow}})=>{
          const r=p.data?.meta ?? found[p.dataIndex];
          if(!r)return '';
          return Object.entries(r).filter(([k,v])=>!Array.isArray(v)&&v!==undefined&&!['bin','source_index'].includes(k)&&!/^q[0-6]$/.test(k))
            .slice(0,24).map(([k,v])=>`${escapeHtml(k)}: <b>${escapeHtml(fmt(v))}</b>`).join('<br/>');
        }},
      grid:{left:18,right:32,top:52,bottom:70,outerBoundsMode: 'same' as const, outerBoundsContain: 'axisLabel' as const},
      legend:{type:'scroll',top:0,textStyle:{color:theme.text}},
      xAxis:{type:'value',name:panel.x_label,nameLocation:'middle',nameGap:38,axisLabel:{color:theme.mutedText},splitLine:{lineStyle:{color:theme.grid}}},
      yAxis:{type:'value',name:panel.y_label,nameTextStyle:{color:theme.mutedText},axisLabel:{color:theme.mutedText},splitLine:{lineStyle:{color:theme.grid}}},
      dataZoom:[{type:'inside',filterMode:'none'},{type:'slider',bottom:6,height:12,filterMode:'none'}],animation:found.length<1000,
    };
    const marks=(ys:number[])=>({symbol:'none',data:ys.map((y,i)=>({yAxis:y,label:{formatter:`${config.thresholdLevelNames?.[i]??fmt(y)} ${panel.unit}`},lineStyle:{color:config.thresholdLevelColors?.[i]??theme.warning,type:'dashed'}}))});
    if(panel.kind==='violin'||panel.kind==='ridgeline'){
      const ridge=panel.kind==='ridgeline';
      const mode=config.analysisMode??'violinBox';
      const densityMax=Math.max(1e-12,...found.flatMap(r=>values(r.density).map(p=>p[1]*(config.densityNormalization==='hours'?Number(r.hours):1))));
      const localMax=(r:ChartRow)=>config.densityNormalization==='peak'?Math.max(1e-12,...values(r.density).map(p=>p[1])):densityMax;
      base.xAxis=ridge?base.xAxis:{type:'category',data:names,axisLabel:{color:theme.mutedText,rotate:names.length>6?30:0}};
      base.yAxis=ridge?{type:'value',min:-.2,max:found.length,interval:1,axisLabel:{color:theme.mutedText,formatter:(n:number)=>names[n]??''},splitLine:{show:false}}:base.yAxis;
      base.series=[{type:'custom',name:panel.title,encode:ridge?{x:[1,5],y:0}:{x:0,y:[1,5]},
        data:found.map((r,i)=>({value:[i,values(r.density)[0]?.[0]??r.minimum,r.q1,r.median,r.q3,values(r.density).at(-1)?.[0]??r.maximum],meta:r})),
        renderItem:(p:{dataIndex:number},api:RenderApi)=>{
          const r=found[p.dataIndex],index=p.dataIndex;
          const center=api.coord(ridge?[0,index]:[index,Number(r.median)]);
          const cell=Math.abs(api.size(ridge?[0,1]:[1,0])[ridge?1:0])*.4;
          const d=values(r.density),scale=localMax(r),mult=config.densityNormalization==='hours'?Number(r.hours):1;
          const points=d.map(([v,w])=>ridge?[api.coord([v,index])[0],center[1]-w*mult/scale*cell]:[center[0]+w*mult/scale*cell,api.coord([index,v])[1]]);
          const opposite=ridge?[api.coord([Number(r.maximum),index]),api.coord([Number(r.minimum),index])]:[...d].reverse().map(([v,w])=>[center[0]-w*mult/scale*cell,api.coord([index,v])[1]]);
          const children:unknown[]=[];
          if(mode!=='boxplot'||ridge)children.push({type:'polygon',shape:{points:[...points,...opposite]},style:{fill:theme.palette[index%theme.palette.length],opacity:.55,stroke:theme.palette[index%theme.palette.length]}});
          if(!ridge&&mode!=='violin'){
            const q1=api.coord([index,Number(r.q1)])[1],q3=api.coord([index,Number(r.q3)])[1],median=api.coord([index,Number(r.median)])[1];
            children.push({type:'rect',shape:{x:center[0]-8,y:q3,width:16,height:Math.max(1,q1-q3)},style:{fill:theme.tooltipBg,stroke:theme.text}},
              {type:'line',shape:{x1:center[0]-10,y1:median,x2:center[0]+10,y2:median},style:{stroke:theme.text,lineWidth:2}});
          }
          if(!ridge&&mode==='violin')children.push({type:'line',shape:{x1:center[0],x2:center[0],y1:api.coord([index,Number(r.q1)])[1],y2:api.coord([index,Number(r.q3)])[1]},style:{stroke:theme.text,lineWidth:3}},
            {type:'line',shape:{x1:center[0]-5,x2:center[0]+5,y1:api.coord([index,Number(r.median)])[1],y2:api.coord([index,Number(r.median)])[1]},style:{stroke:theme.text,lineWidth:2}});
          if(!ridge&&(config.showWhiskers??true))children.push({type:'line',shape:{x1:center[0],x2:center[0],y1:api.coord([index,Number(r.whisker_low)])[1],y2:api.coord([index,Number(r.whisker_high)])[1]},style:{stroke:theme.text}});
          return {type:'group',children};
        }},...(!ridge&&(config.showOutliers??true)?[{type:'scatter',name:'Ausreißer',symbolSize:4,data:found.flatMap(r=>(r.outliers as number[]??[]).map(v=>({value:[label(r),v],meta:r})))}]:[])];
    } else if(panel.kind==='calendar'){
      const calendars=[...new Set(found.map(r=>`${text(r.label)}|${text(r.day).slice(0,4)}`))];
      const maximum=panel.rows.reduce((m,r)=>Math.max(m,number(r.y)??0),1);
      base.calendar=calendars.map((key,i)=>({top:42+i*155,left:55,right:25,range:key.split('|')[1],cellSize:['auto',16],yearLabel:{show:false},
        monthLabel:{color:theme.text},dayLabel:{color:theme.mutedText,firstDay:1},itemStyle:{color:theme.tooltipBg,borderColor:theme.grid},splitLine:{lineStyle:{color:theme.grid}}}));
      base.title=calendars.map((key,i)=>({text:key.replace('|',' · '),left:55,top:20+i*155,textStyle:{color:theme.text,fontSize:11}}));
      base.visualMap={min:panel.rows.reduce((m,r)=>Math.min(m,number(r.y)??0),0),max:maximum,calculable:true,orient:'horizontal',bottom:0,inRange:{color:[theme.palette[0],theme.warning,theme.danger]},textStyle:{color:theme.text}};
      base.series=calendars.map((key,i)=>({type:'heatmap',coordinateSystem:'calendar',calendarIndex:i,
        data:found.filter(r=>`${text(r.label)}|${text(r.day).slice(0,4)}`===key&&r.y!==null).map(r=>({value:[r.day,r.y],meta:r}))}));
      delete base.xAxis;delete base.yAxis;delete base.grid;delete base.dataZoom;
    } else if(panel.kind==='matrix'){
      const xs=[...new Set(found.map(r=>text(r.x)))],ys=[...new Set(found.map(r=>text(r.y)))];
      base.xAxis={type:'category',data:xs,axisLabel:{color:theme.mutedText,rotate:45,hideOverlap:true}};
      base.yAxis={type:'category',data:ys,axisLabel:{color:theme.mutedText}};
      base.visualMap={min:panel.unit==='r'?-1:0,max:panel.unit==='r'?1:Math.max(1,...found.map(r=>number(r.value)??0)),bottom:0,calculable:true,orient:'horizontal',inRange:{color:[theme.palette[0],theme.tooltipBg,theme.warning]},textStyle:{color:theme.text}};
      base.series=[{type:'heatmap',data:found.filter(r=>r.value!==null).map(r=>({value:[xs.indexOf(text(r.x)),ys.indexOf(text(r.y)),r.value],meta:r}))}];
    } else if(panel.kind==='scatter'||panel.kind==='hexbin'||panel.kind==='quadrant'||panel.kind==='frontier'||panel.kind==='episodes'){
      const pts=found.filter(r=>number(panel.kind==='episodes'?r.hours:r.x)!==null&&number(panel.kind==='episodes'?r.peak:r.y)!==null);
      base.series=[{type:'scatter',name:panel.title,symbol:(panel.kind==='hexbin'||panel.density)?'path://M0,-1L.866,-.5L.866,.5L0,1L-.866,.5L-.866,-.5Z':'circle',
        symbolSize:(panel.kind==='hexbin'||panel.density)?18:panel.kind==='episodes'?(v:number[])=>Math.min(34,6+Math.sqrt(Math.abs(v[2]??0))):9,
        data:pts.map(r=>({value:panel.kind==='episodes'?[r.hours,r.peak,r.intensity]:[r.x,r.y,config.analysisMode==='colour'?r.z??null:r.hours],meta:r,
          itemStyle:{color:panel.kind==='frontier'?(r.admissible===false?theme.danger:r.frontier?theme.success:theme.mutedText):
            r.classification==='new'||r.change==='worsening'?theme.danger:r.classification==='resolved'||r.change==='relief'?theme.success:r.classification==='persistent'?theme.warning:config.analysisMode==='colour'&&number(r.z)===null?theme.mutedText:undefined,opacity:.7}}))}];
      if(panel.kind==='hexbin'||panel.density||config.analysisMode==='colour')base.visualMap={dimension:2,min:Math.min(...pts.map(r=>number(config.analysisMode==='colour'?r.z:r.hours)??0)),max:Math.max(1,...pts.map(r=>number(config.analysisMode==='colour'?r.z:r.hours)??0)),right:0,calculable:true,inRange:{color:[theme.palette[0],theme.warning,theme.danger]},textStyle:{color:theme.text}};
      if(panel.kind==='quadrant'&&pts.length){
        const min=Math.min(...pts.map(r=>Math.min(Number(r.x),Number(r.y)))),max=Math.max(...pts.map(r=>Math.max(Number(r.x),Number(r.y))));
        (base.series as unknown[]).push({type:'line',name:'REF = Planung',showSymbol:false,data:[[min,min],[max,max]],lineStyle:{color:theme.mutedText,type:'dashed'}});
        const bounds=[...new Set((panel.limits??[]).flatMap(r=>[r.lower_limit,r.upper_limit]).filter((v):v is number=>typeof v==='number'))];
        (base.series as Record<string,unknown>[])[0].markLine={symbol:'none',data:bounds.flatMap(v=>[{xAxis:v,lineStyle:{color:theme.warning,type:'dashed'}},{yAxis:v,lineStyle:{color:theme.warning,type:'dashed'}}])};
      }
      if(config.regression&&panel.regression?.slope!=null&&pts.length){
        const lo=Math.min(...pts.map(r=>Number(r.x))),hi=Math.max(...pts.map(r=>Number(r.x))),m=panel.regression.slope,c=panel.regression.intercept??0;
        (base.series as unknown[]).push({type:'line',name:'Gewichtete Regression',showSymbol:false,data:[[lo,m*lo+c],[hi,m*hi+c]],lineStyle:{color:theme.warning}});
      }
    } else if(panel.kind==='timeline'||panel.kind==='waterfall'||panel.kind==='range'){
      const timeline=panel.kind==='timeline';
      const labels=found.map(r=>timeline?`${text(r.scenario_name)} · ${text(r.element_name)} · ${text(r.side)}`:label(r));
      base[timeline?'yAxis':'xAxis']={type:'category',data:labels,axisLabel:{color:theme.mutedText,hideOverlap:true}};
      if(timeline)base.xAxis={type:'time',axisLabel:{color:theme.mutedText},name:'UTC'};
      base.series=[{type:'custom',encode:timeline?{x:[1,2],y:0}:{x:0,y:[1,2]},data:found.map((r,i)=>({value:[i,
        timeline?Number(r.start)*1000:panel.kind==='range'?r.low:r.start,timeline?Number(r.stop)*1000:panel.kind==='range'?r.high:r.stop],meta:r})),
        renderItem:(p:{dataIndex:number},api:RenderApi)=>{
          const r=found[p.dataIndex],i=p.dataIndex;
          const a=timeline?api.coord([Number(r.start)*1000,i]):api.coord([i,Number(panel.kind==='range'?r.low:r.start)]);
          const b=timeline?api.coord([Number(r.stop)*1000,i]):api.coord([i,Number(panel.kind==='range'?r.high:r.stop)]);
          const size=Math.abs(api.size(timeline?[0,1]:[1,0])[timeline?1:0])*.6;
          return {type:'rect',shape:timeline?{x:a[0],y:a[1]-size/2,width:Math.max(1,b[0]-a[0]),height:size}:
            {x:a[0]-size/2,y:Math.min(a[1],b[1]),width:size,height:Math.max(1,Math.abs(b[1]-a[1]))},
            style:{fill:r.side==='missing'?theme.mutedText:Number(r.y)<0?theme.success:theme.palette[i%theme.palette.length],opacity:.8}};
        }}];
    } else if(panel.kind==='fan'){
      const buckets=[...new Set(found.map(r=>text(r.bucket)))].sort();
      base.xAxis={type:'category',data:buckets,axisLabel:{color:theme.mutedText,hideOverlap:true}};
      const series:unknown[]=[];
      groups.forEach((group,idx)=>{
        const part=found.filter(r=>label(r)===group),percentiles=values(part[0]?.bands).map(p=>p[0]);
        const lookup=new Map(part.map(r=>[text(r.bucket),r]));
        const at=(bucket:string,p:number)=>{const r=lookup.get(bucket);return r?values(r.bands).find(v=>v[0]===p)?.[1]??null:null;};
        const below=percentiles.filter(p=>p<50),above=percentiles.filter(p=>p>50).sort((a,b)=>b-a);
        below.forEach((lo,i)=>{const hi=above[i];if(hi===undefined)return;
          const stack=`band-${idx}-${i}`,color=theme.palette[idx%theme.palette.length];
          series.push({type:'line',name:`${group} · P${lo}–P${hi}`,stack,stackStrategy:'all',showSymbol:false,silent:true,lineStyle:{opacity:0},
            data:buckets.map(bucket=>at(bucket,lo)),areaStyle:{opacity:0},emphasis:{disabled:true}});
          series.push({type:'line',name:`${group} · P${lo}–P${hi}`,stack,stackStrategy:'all',showSymbol:false,lineStyle:{opacity:0},
            data:buckets.map(bucket=>{const a=at(bucket,lo),b=at(bucket,hi);return a!==null&&b!==null?{value:b-a,meta:lookup.get(bucket)}:null;}),
            areaStyle:{color,opacity:.06+i*.055},connectNulls:false});
        });
        [0,50,100].forEach(p=>series.push({type:'line',name:`${group} · P${p}`,showSymbol:false,connectNulls:false,
          data:buckets.map(bucket=>({value:at(bucket,p),meta:lookup.get(bucket)})),
          lineStyle:{width:p===50?2.5:1,type:p===50?'solid':'dotted',opacity:p===50?1:.5,color:theme.palette[idx%theme.palette.length]},
          markLine:idx===0&&p===50?marks(config.thresholdLevels??[]):undefined}));
      });
      base.series=series;
    } else if(panel.kind==='bars'||panel.kind==='pareto'||panel.kind==='histogram'){
      const histogram=panel.kind==='histogram';
      const xs=histogram?[...new Set(found.map(r=>Number(r.x)))].sort((a,b)=>a-b):names;
      base.xAxis={type:'category',data:xs,axisLabel:{color:theme.mutedText,rotate:histogram?0:35,hideOverlap:true},name:panel.x_label};
      base.series=groups.map(group=>({type:'bar',name:group,barMaxWidth:34,
        data:xs.map(x=>{const r=found.find(r=>text(r.group??r.label??'Results')===group&&(histogram?r.x===x:label(r)===x));return r?{value:config.analysisMode==='relative'&&histogram?r.percent:r.y,meta:r}:null;})}));
      if(panel.kind==='pareto'){
        base.yAxis=[base.yAxis,{type:'value',min:0,max:100,name:'Kumulierter Anteil (%)',axisLabel:{color:theme.mutedText}}];
        (base.series as unknown[]).push({type:'line',name:'Kumulierter Anteil',yAxisIndex:1,data:found.map(r=>({value:r.cumulative,meta:r})),lineStyle:{color:theme.warning}});
      }
    } else {
      const points=found.map(r=>number(r.x));
      const categorical=points.some(x=>x===null);
      base.xAxis={...(base.xAxis as object),type:panel.time_axis?'time':categorical?'category':'value'};
      const series:Record<string,unknown>[]=[];
      groups.forEach((group,index)=>{
        const part=found.filter(r=>text(r.group??r.label??'Results')===group);
        const x=(r:ChartRow)=>panel.time_axis?Number(r.x)*1000:r.x;
        if(config.aggregation==='MINMAX'&&panel.time_axis&&!group.endsWith(' · rolling')){
          const stack=`range-${index}`;
          series.push({type:'line',name:group+' · Min/Max',stack,stackStrategy:'all',showSymbol:false,lineStyle:{opacity:0},areaStyle:{opacity:0},data:part.map(r=>[x(r),r.low])},
            {type:'line',name:group+' · Min/Max',stack,stackStrategy:'all',showSymbol:false,lineStyle:{opacity:0},areaStyle:{opacity:.16,color:theme.palette[index%theme.palette.length]},
              data:part.map(r=>({value:[x(r),r.low===null||r.high===null?null:Number(r.high)-Number(r.low)],meta:r})),connectNulls:false});
        }
        series.push({type:'line',name:group,showSymbol:false,connectNulls:false,step:panel.title.includes('Cumulative')?'start':panel.title.includes('Duration')||panel.cost_duration?'end':false,
          data:part.map(r=>({value:[x(r),r.y],meta:r})),markLine:marks(config.thresholdLevels??[])});
      });
      base.series=series;
      const limits=found.filter(r=>r.lower_limit!==null&&r.lower_limit!==undefined&&r.upper_limit!==null&&r.upper_limit!==undefined);
      if(config.showBand&&limits.length&&(base.series as Record<string,unknown>[])[0]){
        const first=limits[0];
        if(limits.every(r=>r.lower_limit===first.lower_limit&&r.upper_limit===first.upper_limit))
          (base.series as Record<string,unknown>[])[0].markArea={silent:true,itemStyle:{color:withAlpha(theme.success,.12)},data:[[{yAxis:first.lower_limit},{yAxis:first.upper_limit}]]};
      }
      if(config.highlightViolations)(base.series as unknown[]).push({type:'scatter',name:'Grenzwertverletzung',symbolSize:5,itemStyle:{color:theme.danger},
        data:found.filter(r=>r.y!==null&&((number(r.upper_limit)!==null&&Number(r.y)>Number(r.upper_limit))||(number(r.lower_limit)!==null&&Number(r.y)<Number(r.lower_limit))))
          .map(r=>({value:[panel.time_axis?Number(r.x)*1000:r.x,r.y],meta:r}))});
    }
    const operational=['violin','fan'].includes(panel.kind)?[...new Set(found.flatMap(r=>[number(r.lower_limit),number(r.upper_limit)]).filter((v):v is number=>v!==null))]:[];
    const thresholds=[...new Set([...(config.thresholdLevels??[]),...operational])];
    if(['violin','ridgeline','fan','histogram'].includes(panel.kind)&&thresholds.length&&(base.series as unknown[])?.length){
      const horizontal=panel.kind==='ridgeline'||panel.kind==='histogram';
      (base.series as Record<string,unknown>[])[0].markLine={symbol:'none',data:thresholds.map(v=>({[horizontal?'xAxis':'yAxis']:v,label:{formatter:`${fmt(v)} ${panel.unit}`},lineStyle:{color:theme.warning,type:'dashed'}}))};
    }
    if(!Array.isArray(base.yAxis)&&panel.kind!=='calendar'&&panel.kind!=='matrix'&&panel.kind!=='ridgeline')base.yAxis={...(base.yAxis as object),type:config.yAxisLog?'log':'value',...(config.yAxisScaleType==='manual'?{min:config.yAxisMin,max:config.yAxisMax}:{scale:true})};
    if(panel.kind==='histogram'&&config.analysisMode==='relative')base.yAxis={...(base.yAxis as object),name:'Gültige Dauer (%)'};
    return base as EChartsCoreOption;
  },[panel,config,theme,year]);
  const categories=panel.kind==='matrix'?new Set(panel.rows.map(r=>text(r.y))).size:panel.kind==='ridgeline'?new Set(panel.rows.map(label)).size*2:panel.kind==='timeline'?panel.rows.length:0;
  const height=panel.kind==='calendar'?Math.max(330,new Set(panel.rows.filter(r=>text(r.day).startsWith(year)).map(r=>text(r.label))).size*155+80):plotHeight(config.plotHeight,categories);
  return <>{panel.kind==='calendar'&&years.length>1&&<label className="chart-option">Kalenderjahr<select className="ab-control" value={year} onChange={e=>setSelectedYear(e.target.value)}>{years.map(y=><option key={y}>{y}</option>)}</select></label>}<ReactECharts echarts={echarts} option={option} notMerge style={{height}} onEvents={{click:(event)=>{
    const p=event as {dataIndex?:number;data?:{meta?:ChartRow}};
    const row=p.data?.meta ?? panel.rows[p.dataIndex??-1];
    if(row)onPick(row);
  }}}/></>;
}
