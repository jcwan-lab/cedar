import {
  createContext,
  useContext,
  useLayoutEffect,
  useMemo,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import type { NavigatorFocus } from "../../core/types/navigator";

interface Entry {
  focus: NavigatorFocus;
  title?: string;
  priority: number;
}
export interface LocalLink {
  label: string;
  visit: () => void;
}
const emptyLinks: LocalLink[] = [];
function createStore() {
  let links = emptyLinks;
  const registryListeners = new Set<() => void>();
  const layers = new Set<Entry>();
  const listeners = new Set<() => void>();
  function publish() {
    listeners.forEach((fn) => fn());
  }
  return {
    refreshRegistry: () => registryListeners.forEach((refresh) => refresh()),
    onRegistryChange(refresh: () => void) {
      registryListeners.add(refresh);
      return () => {
        registryListeners.delete(refresh);
      };
    },
    getLinks: () => links,
    setLinks(value: LocalLink[]) {
      links = value;
      publish();
      return () => {
        if (links === value) {
          links = emptyLinks;
          publish();
        }
      };
    },
    register(entry: Entry) {
      layers.add(entry);
      publish();
      return () => {
        layers.delete(entry);
        publish();
      };
    },
    current: () => [...layers].sort((a, b) => b.priority - a.priority)[0],
    subscribe(fn: () => void) {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
  };
}
const Store = createContext<ReturnType<typeof createStore> | null>(null);
export function PageState({ children, scope }: { children: ReactNode; scope: string }) {
  const store = useMemo(createStore, [scope]);
  return <Store.Provider value={store}>{children}</Store.Provider>;
}

export function usePageLayer(focus: NavigatorFocus | null, title?: string, priority = 1) {
  const store = useContext(Store);
  const identity = JSON.stringify(focus);
  useLayoutEffect(() => {
    if (store && focus) return store.register({ focus, title, priority });
  }, [store, identity, title, priority]);
}

export function usePageLayerValue() {
  const store = useContext(Store);
  if (!store) throw new Error("Missing page context");
  return useSyncExternalStore(store.subscribe, store.current);
}

// Platform and CLI tabs are local controls only. Neither labels nor credentials enter chat.
export function useLocalLinks(links: LocalLink[]) {
  const store = useContext(Store);
  useLayoutEffect(() => (links.length ? store?.setLinks(links) : undefined), [store, links]);
}
export function useCurrentLinks() {
  const store = useContext(Store);
  if (!store) throw new Error("Missing page context");
  return useSyncExternalStore(store.subscribe, store.getLinks);
}

// Invalidate only the active registry, without remounting forms or clearing drafts.
export function useRegistryChange(refresh: () => void) {
  const store = useContext(Store);
  useLayoutEffect(() => store?.onRegistryChange(refresh), [store, refresh]);
}

export function useRefreshRegistry() {
  return useContext(Store)?.refreshRegistry;
}
