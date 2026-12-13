import { lookup } from "node:dns/promises";

// The board advertises IPv4. Avoid a second Bonjour lookup for each HTTP
// request, and keep every step of one tool call on the same address.
export async function boardAddress(origin) {
  const address = new URL(origin);
  if (address.protocol === "http:" && address.hostname.endsWith(".local")) {
    address.hostname = (await lookup(address.hostname, { family: 4 })).address;
  }
  return address;
}
