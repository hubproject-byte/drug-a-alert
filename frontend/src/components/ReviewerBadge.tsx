import { useState } from "react";

interface Props {
  reviewer: string | null;
  onChange: (name: string | null) => void;
}

/** Header control: shows who is signed in, or asks for a name once. */
export function ReviewerBadge({ reviewer, onChange }: Props) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");

  if (reviewer && !editing) {
    return (
      <div className="reviewer">
        <span>
          Signed in as <strong>{reviewer}</strong>
        </span>
        <button type="button" className="link-button" onClick={() => { setName(reviewer); setEditing(true); }}>
          Change
        </button>
      </div>
    );
  }

  const valid = name.trim().length >= 2;
  return (
    <form
      className="reviewer reviewer-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (!valid) return;
        onChange(name.trim());
        setEditing(false);
      }}
    >
      <label htmlFor="reviewer-name">Your name</label>
      <input id="reviewer-name" value={name} onChange={(e) => setName(e.target.value)}
        placeholder="e.g. Dr Priya Rao" maxLength={100} autoComplete="name" />
      <button type="submit" className="primary" disabled={!valid}>Sign in</button>
      {editing && <button type="button" onClick={() => setEditing(false)}>Cancel</button>}
    </form>
  );
}
