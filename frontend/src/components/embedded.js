import { createContext, useContext } from 'react';

/**
 * Set by a hub around the page it shows: the DOM nodes of the hub header's description and actions areas. A page's
 * own PageHeader then fills those (through a portal) instead of drawing a second header.
 */
export const HubSlotsContext = createContext(null);
export const useHubSlots = () => useContext(HubSlotsContext);

/** True when a page is rendered inside a hub. */
export const useEmbedded = () => useContext(HubSlotsContext) !== null;
