import { useMutation } from "@tanstack/react-query";
import { downloadFile } from "../../../../../api/client";
import { Icon } from "../../../../../components/Icon";
import { apiMessage } from "../../../../../lib/apiError";

/** A button that saves a file the server makes. */
export function DownloadFile({ label, url, name }: { label: string; url: string; name: string }) {
  const download = useMutation({ mutationFn: () => downloadFile(url, name) });
  return (
    <>
      <button type="button" className="btn-ghost" disabled={download.isPending} aria-busy={download.isPending} onClick={() => download.mutate()}><Icon name="Download" />{label}</button>
      {download.isError && <span className="error-text" role="alert">{apiMessage(download.error)}</span>}
    </>
  );
}
