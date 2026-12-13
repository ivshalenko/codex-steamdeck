import {createRoot} from 'react-dom/client';
import plugin from '../../decky/src/index';
import {ModalHost} from './ui-mock';

const scenario=(window as any).__scenario||{};
const {content}=(plugin as any)();
const Fullscreen=(window as any).__routes['/deck-ai'];
createRoot(document.getElementById('root')!).render(<><div className="preview-slot">{scenario.fullscreen?<Fullscreen/>:content}</div><ModalHost/></>);
