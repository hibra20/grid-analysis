import type { Network } from '../gridhorizon/netmap/types';
import { drawNetwork } from './draw';
import type { DrawAnswer } from './messages';

const page = self as unknown as { onmessage: (event: MessageEvent<Network>) => void; postMessage: (answer: DrawAnswer) => void };

page.onmessage = ({ data }) => {
  drawNetwork(data, (progress) => page.postMessage({ progress })).then(
    (views) => page.postMessage({ views }),
    (error: unknown) => page.postMessage({ error: error instanceof Error ? error.message : String(error) }));
};
