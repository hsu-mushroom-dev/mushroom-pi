import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { Device, Status } from "../api/types";
import { api, ApiError } from "../api/client";
import { stale } from "../domain/status";
export type Command = { device: Device | "mode"; value: boolean };
export async function applyCommand({
  device,
  value,
}: Command): Promise<Status> {
  const abort = new AbortController();
  let poll: ReturnType<typeof setInterval> | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      reject(new Error("적용에 실패했어요"));
      abort.abort();
    }, 10000);
  });
  const run = async () => {
    if (device === "mode") await api.settings(value, abort.signal);
    else if (!(await api.control(device, value, abort.signal)).applied)
      throw new Error("적용에 실패했어요");
    return new Promise<Status>((resolve, reject) => {
      let fetching = false;
      poll = setInterval(async () => {
        if (fetching) return;
        fetching = true;
        try {
          const next = await api.status(abort.signal);
          if (
            !stale(next) &&
            (device === "mode"
              ? next.mode === (value ? "auto" : "manual")
              : next[device] === value)
          )
            resolve(next);
        } catch (error) {
          if (error instanceof ApiError && error.code === 422) reject(error);
        } finally {
          fetching = false;
        }
      }, 2000);
    });
  };
  try {
    return await Promise.race([run(), timeout]);
  } finally {
    clearTimeout(timer);
    clearInterval(poll);
    abort.abort();
  }
}
export function useControl() {
  const query = useQueryClient();
  return useMutation({
    mutationFn: applyCommand,
    retry: false,
    onSuccess: async (data) => {
      await query.cancelQueries({ queryKey: ["status"] });
      query.setQueryData(["status"], data);
    },
  });
}
