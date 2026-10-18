// Values sent to the API remain metres/block, including older saved requests.
export const DEFAULT_METERS_PER_BLOCK = 2;
export const SCALES = [0.5, 1, 2, 3, 4, 8];

export function geographicSize([west, south, east, north]) {
  const radians = value => value * Math.PI / 180, r = 6371000;
  return [2*r*Math.asin(Math.abs(Math.cos(radians((north+south)/2))*Math.sin(radians(east-west)/2))),
    2*r*Math.asin(Math.abs(Math.sin(radians(north-south)/2)))];
}

export function blockDimensions(bbox, metresPerBlock, engine='arnis') {
  if(engine==='arnis')return geographicSize(bbox).map(metres=>Math.floor(Math.floor(metres)/metresPerBlock)+1);
  const [west,south,east,north]=bbox;
  return [(east-west)*111320*Math.cos((north+south)/2*Math.PI/180),(north-south)*111320]
    .map(metres=>Math.max(1,Math.ceil(metres/metresPerBlock-1e-7)));
}

export function fitScale(bbox, preferred, engine='arnis') {
  return SCALES.find(value=>value>=preferred&&Math.max(...blockDimensions(bbox,value,engine))<=1024)??8;
}

export function scaleLabel(metresPerBlock) {
  const perMetre=metresPerBlock===3?'⅓':String(1/metresPerBlock);
  return `${perMetre} ${metresPerBlock===1?'block':'blocks'}/m · ${metresPerBlock} m/block`;
}
