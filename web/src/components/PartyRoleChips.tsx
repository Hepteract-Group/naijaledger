import { formatPartyRoleLabels } from "../parties/roles";

type PartyRoleChipsProps = {
  roles: string[] | null | undefined;
  /** Accessible label for the chip group. */
  label?: string;
};

/** Title-case OCDS role chips; renders nothing when roles are empty. */
export function PartyRoleChips({ roles, label = "Roles" }: PartyRoleChipsProps) {
  const labels = formatPartyRoleLabels(roles);
  if (!labels.length) {
    return null;
  }

  return (
    <ul className="party-role-chips" aria-label={label}>
      {labels.map((roleLabel) => (
        <li key={roleLabel} className="party-role-chips__chip">
          {roleLabel}
        </li>
      ))}
    </ul>
  );
}
