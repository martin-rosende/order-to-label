# Security

## Report a problem

Please do not open a public issue. Use **Security, Report a vulnerability** in this repository. Never send real keys, labels or customer data.

## What the app protects

- **Your keys.** They are saved in `~/.order-to-label/.env`, never in this folder. The page can learn that a secret is saved, but not read it. Shopify's own tool keeps its login.
- **Your money.** A record is saved before Correos is asked, so a lost answer never makes a second shipment by itself.
- **Your customers.** Records do not hold names or addresses. Labels do, and they are deleted 30 days after the order is finished, the next time you open the app.
- **The local page.** It listens on `127.0.0.1` only. Every request that reads orders or changes something needs the right host, the right origin and a key that is new each time. The page loads nothing from the internet.
- **Downloads.** Node.js is checked against its published SHA-256. Shopify's tool has a fixed version and comes from npm.

## What it cannot protect

- A program that runs as your user can read your files, also these ones.
- On Linux, another user of the same computer could see the key of the page while the browser opens.
- If you close the app but leave its browser tab open, another user of the same computer could start a program on the same port and receive what you type there. Close the tab too. The Mac app has its own window, so it does not have this problem.
- Your browser history and the terminal hold the address of the page. Its key stops working when you close the app.
