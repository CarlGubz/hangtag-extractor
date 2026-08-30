import { useRef, useState } from "react";

interface Props {
  onExtract: (file: File) => void;
  busy: boolean;
  error: string | null;
}

export default function UploadPanel({ onExtract, busy, error }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  function pick(f: File | undefined | null) {
    if (f && f.name.toLowerCase().endsWith(".pdf")) setFile(f);
  }

  return (
    <div className="card">
      <h2>Upload hangtag</h2>

      <div
        className={`dropzone${drag ? " drag" : ""}`}
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          pick(e.dataTransfer.files?.[0]);
        }}
      >
        <div className="dz-title">Drop a hangtag PDF here</div>
        <div className="dz-sub">or click to browse</div>
        {file && <div className="dz-file">{file.name}</div>}
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf"
          hidden
          onChange={(e) => pick(e.target.files?.[0])}
        />
      </div>

      <button className="btn" disabled={!file || busy} onClick={() => file && onExtract(file)}>
        {busy ? "Reading tag…" : "Extract Details"}
      </button>

      {error && <div className="error">{error}</div>}
    </div>
  );
}
