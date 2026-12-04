"use client";

import { useCallback, useEffect, useState } from "react";

import { getHealth } from "./health";
import type { Health } from "./types";

/** health is undefined while loading and null when /health could not be reached. */
export function useHealth(): { health: Health | null | undefined; retry: () => void } {
  const [health, setHealth] = useState<Health | null | undefined>(undefined);
  const [round, setRound] = useState(0);
  useEffect(() => {
    let alive = true;
    void getHealth().then((h) => {
      if (alive) setHealth(h);
    });
    return () => {
      alive = false;
    };
  }, [round]);
  const retry = useCallback(() => {
    setHealth(undefined);
    setRound((r) => r + 1);
  }, []);
  return { health, retry };
}
