import { centredView, intersects, MapSpatialIndex, viewedBox, type MapBox, type MapView } from './mapViewport';

export interface ViewportPaint {
  nodes:SVGGraphicsElement[]; all:SVGElement[]; heat:SVGGElement|null; hit:SVGGElement|null;
  visible:boolean;
}

function bounds(node:SVGGraphicsElement,inverse:DOMMatrix):MapBox {
  const box=node.getBBox(),matrix=node.getCTM();
  if(!matrix)return {x:box.x,y:box.y,width:box.width,height:box.height};
  const transform=inverse.multiply(matrix);
  // Transform the two edge vectors once. Their signed extents include all four corners,
  // including rotated, sheared and mirrored equipment.
  const {a, b, c, d, e, f} = transform;
  const dx = a * box.width, dy = b * box.width;
  const ex = c * box.height, ey = d * box.height;
  return {
    x: a * box.x + c * box.y + e + Math.min(0, dx) + Math.min(0, ex),
    y: b * box.x + d * box.y + f + Math.min(0, dy) + Math.min(0, ey),
    width: Math.abs(dx) + Math.abs(ex), height: Math.abs(dy) + Math.abs(ey),
  };
}

interface GeometryGroup { node: SVGGElement; box: MapBox; visible: boolean }

/** Batch consecutive equipment siblings. Leave drawings with custom CSS selectors or references in their original tree. */
function groupEquipment(svg: SVGSVGElement, paints: ViewportPaint[], boxes: MapBox[]): GeometryGroup[] {
  if (paints.length < 2000 || svg.querySelector('style,use,animate,animateTransform,set')) return [];
  const nodes = new Map<Element, MapBox>();
  const parents = new Set<Element>();
  paints.forEach((paint, i) => {
    for (const node of paint.nodes) {
      const parent = node.parentElement;
      if (!parent || parent.localName !== 'g') continue;
      nodes.set(node, boxes[i]);
      parents.add(parent);
    }
  });
  const groups: GeometryGroup[] = [];
  for (const parent of parents) {
    if (parent.childElementCount < 64) continue;
    let batch: Element[] = [];
    const flush = () => {
      if (batch.length >= 16) {
        const group = document.createElementNS('http://www.w3.org/2000/svg', 'g');
        let x=Infinity, y=Infinity, endX=-Infinity, endY=-Infinity;
        parent.insertBefore(group, batch[0]);
        for (const item of batch) {
          const box = nodes.get(item)!;
          x=Math.min(x,box.x); y=Math.min(y,box.y);
          endX=Math.max(endX,box.x+box.width); endY=Math.max(endY,box.y+box.height);
          group.append(item);
        }
        groups.push({node:group, box:{x,y,width:endX-x,height:endY-y}, visible:true});
      }
      batch = [];
    };
    for (const child of Array.from(parent.children)) {
      if (!nodes.has(child)) { flush(); continue; }
      batch.push(child);
      if (batch.length===64) flush();
    }
    flush();
  }
  return groups;
}

/** Keep the complete imported drawing, but paint/hit-test only equipment intersecting the viewBox. */
export class SvgMapViewport<P extends ViewportPaint = ViewportPaint> {
  readonly extent:MapBox;
  readonly boxes:MapBox[];
  visible=new Set<number>();
  overview=false;
  private index:MapSpatialIndex;
  private labels:{node:SVGGraphicsElement;box:MapBox;font:number;display:string}[];
  private labelIndex:MapSpatialIndex;
  private visibleLabels=new Set<number>();
  private largestLabelFont = 0;
  private groups: GeometryGroup[];
  private equipmentRegion: MapBox | null = null;
  private aspect: string | null;
  readonly svg:SVGSVGElement;
  readonly paints:P[];
  constructor(svg:SVGSVGElement,paints:P[]) {
    this.svg=svg;this.paints=paints;
    this.aspect = svg.getAttribute('preserveAspectRatio');
    const base=svg.viewBox.baseVal;
    this.extent={x:base.x,y:base.y,width:base.width||100,height:base.height||100};
    const root=svg.getCTM()?.inverse()??new DOMMatrix();
    this.boxes=paints.map(paint=>{
      if (paint.nodes.length === 1) return bounds(paint.nodes[0], root);
      const boxes=paint.nodes.map(node=>bounds(node,root));
      if(!boxes.length)return {x:0,y:0,width:0,height:0};
      const x=Math.min(...boxes.map(b=>b.x)),y=Math.min(...boxes.map(b=>b.y));
      return {x,y,width:Math.max(...boxes.map(b=>b.x+b.width))-x,height:Math.max(...boxes.map(b=>b.y+b.height))-y};
    });
    this.index=new MapSpatialIndex(this.boxes,this.extent);
    // Measure before any visibility writes; otherwise getBBox/getCTM would repeatedly force layout.
    this.labels=Array.from(svg.querySelectorAll<SVGGraphicsElement>('text')).filter(node=>!node.closest('[data-index]'))
      .map(node=>({node,box:bounds(node,root),font:parseFloat(getComputedStyle(node).fontSize)||12,display:node.style.display}));
    this.labelIndex=new MapSpatialIndex(this.labels.map(l=>l.box),this.extent);
    for(const paint of paints) paint.visible=false;
    for(const label of this.labels){
      this.largestLabelFont = Math.max(this.largestLabelFont, label.font);
      label.node.style.display='none';
    }
    this.groups = groupEquipment(svg, paints, this.boxes);
    svg.setAttribute('preserveAspectRatio','none');
  }
  detail(width:number,height:number,index?:number):MapView {
    if(index==null&&this.paints.length>2000){
      index=Math.floor(this.boxes.length/2);
    }
    const box=index==null?this.extent:this.boxes[index]??this.extent;
    const k=this.paints.length>2000?Math.min(40,Math.sqrt(this.paints.length/70)):1;
    return centredView(this.extent,width,height,box.x+box.width/2,box.y+box.height/2,k);
  }
  reframe(width:number,height:number,k:number):MapView {
    const box=this.svg.viewBox.baseVal;
    return centredView(this.extent,width,height,box.x+box.width/2,box.y+box.height/2,k);
  }
  update(view:MapView,width:number,height:number):Set<number> | null {
    if(width<=0||height<=0)return null;
    const box=viewedBox(this.extent,width,height,view);
    this.svg.setAttribute('viewBox', `${box.x} ${box.y} ${box.width} ${box.height}`);
    const padded={x:box.x-box.width*.03,y:box.y-box.height*.03,width:box.width*1.06,height:box.height*1.06};
    // The native viewBox moves every frame. Reuse the overscan while it still covers the screen.
    const previous = this.equipmentRegion;
    const covered = previous && previous.width <= box.width * 1.22 && previous.height <= box.height * 1.22
      && box.x >= previous.x && box.y >= previous.y
      && box.x + box.width <= previous.x + previous.width && box.y + box.height <= previous.y + previous.height;
    const changed = covered ? null : this.updateEquipment(padded);
    const scale=width/box.width;
    const labels=this.largestLabelFont*scale>=7 ? this.labelIndex.query(padded) : new Set<number>();
    for(const i of labels)if(this.labels[i].font*scale<7)labels.delete(i);
    for(const i of this.visibleLabels)if(!labels.has(i))this.labels[i].node.style.display='none';
    for(const i of labels)if(!this.visibleLabels.has(i))this.labels[i].node.style.display=this.labels[i].display;
    this.visibleLabels = labels;
    return changed;
  }
  private updateEquipment(padded: MapBox): Set<number> | null {
    this.equipmentRegion = padded;
    for (const group of this.groups) {
      const visible = intersects(group.box, padded);
      if (visible !== group.visible) {
        group.node.style.display = visible ? '' : 'none';
        group.visible = visible;
      }
    }
    const next=this.index.query(padded);
    const overview=next.size>2000;
    // The native SVG viewport clips original geometry. Touch only the dynamic
    // overlays entering/leaving the view, keeping the original Figma tree intact.
    const modeChanged = this.overview !== overview;
    const entered = new Set<number>();
    let changed = modeChanged;
    for(const i of this.visible)if(!next.has(i)){
      const paint=this.paints[i];paint.visible=false;
      if(paint.heat)paint.heat.style.display='none';
      if(paint.hit)paint.hit.style.display='none';
      changed=true;
    }
    for(const i of next){
      const paint=this.paints[i];
      if(!this.visible.has(i)){
        paint.visible=true;entered.add(i);changed=true;
      }
      if(paint.hit&&(this.overview!==overview||!this.visible.has(i)))paint.hit.style.display=overview?'none':'';
    }
    this.visible = next;
    this.overview = overview;
    return changed ? (modeChanged ? next : entered) : null;
  }
  dispose():void {
    for (const {node} of this.groups) node.replaceWith(...Array.from(node.children));
    const {x,y,width,height}=this.extent;
    this.svg.setAttribute('viewBox', `${x} ${y} ${width} ${height}`);
    if (this.aspect === null) this.svg.removeAttribute('preserveAspectRatio');
    else this.svg.setAttribute('preserveAspectRatio',this.aspect);
    for(const label of this.labels)label.node.style.display=label.display;
  }
}
