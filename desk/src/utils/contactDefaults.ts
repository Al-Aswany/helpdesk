/**
 * Pure default-state factory for the Create Contact dialog.
 *
 * Kept free of Vue/frappe-ui imports so Desk unit tests can exercise it directly
 * under `node --test`.
 */
export interface NewContactDefaults {
  firstName: string;
  lastName: string;
  image: string;
  email: string;
  phone: string;
  timezone: string;
  customer: string;
  invite: boolean;
}

export function defaultNewContactState(): NewContactDefaults {
  return {
    firstName: "",
    lastName: "",
    image: "",
    email: "",
    phone: "",
    timezone: "",
    customer: "",
    // Keep portal invitation opt-in so creating a contact never sends an
    // accidental invitation email or creates a portal User unless checked.
    invite: false,
  };
}
