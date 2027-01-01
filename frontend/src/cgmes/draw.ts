import { levelOf, Model } from '../gridhorizon/netmap/model';
import { networkSvg } from '../gridhorizon/netmap/svg';
import type { Network } from '../gridhorizon/netmap/types';
import type { View } from './messages';

/** The legend of GridHorizon; the dashboard has its own, with its own voltage colours. */
const LEGEND = /<g data-legend="[^"]*">.*?<text [^>]*font-size="11"[^>]*>[^<]*<\/text><\/g>/gs;

/** The network as geographic map (only with coordinates in the files) and as single line, by the rules of GridHorizon. */
export async function drawNetwork(network: Network, progress: (share: number) => void = () => undefined): Promise<Partial<Record<View, string>>> {
  const model = new Model(network), views: Partial<Record<View, string>> = {};
  const levels = [...new Set(network.nodes.filter((n) => n.site).map((n) => levelOf(n.kv)))].filter((kv): kv is number => kv !== null);
  const options = { levels, map: true, stationNames: true, lineNames: true };
  if (network.geo) views.geo = networkSvg(model.in('geo'), options).replace(LEGEND, '');
  await model.arrange(progress);
  views.plan = networkSvg(model.in('schematic'), options).replace(LEGEND, '');
  return views;
}
