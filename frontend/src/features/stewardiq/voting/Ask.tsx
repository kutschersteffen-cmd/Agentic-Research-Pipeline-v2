import { Modal } from "../../../components/Modal";

/** A question with `Cancel`, which changes nothing. */
export function Ask({ title, text, yes, onYes, onClose }: { title: string; text: string; yes: string; onYes: () => void; onClose: () => void }) {
  return (
    <Modal title={title} compact noClose onClose={onClose}>
      <p>{text}</p>
      <div className="va-actions">
        <button type="button" className="va-button va-main" onClick={() => { onClose(); onYes(); }}>{yes}</button>
        <button type="button" className="va-button" onClick={onClose}>Cancel</button>
      </div>
    </Modal>
  );
}
