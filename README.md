# order-to-label

Turns a paid Shopify order into a Correos (Spain) shipping label, then adds the tracking number to the order.

Status: private, in development. It reads an order and checks it. It does not make labels yet.

Unofficial project, not affiliated with Correos or Shopify.

## Try it

Needs Python 3. Nothing to install.

```
python3 order_to_label.py examples/order.json
python3 -m unittest
```

The input is a Shopify Admin GraphQL order response saved as JSON. The example is made up. Only mainland Spain and the Balearic Islands are supported.

The check does not look up the street or the city. It finds missing fields, streets with no number, and postcodes that do not match the province.

## How it will work

This is the plan. Today only the check exists, as the command above.

Setup, once per shop:

1. Create an app for your own shop in the Shopify Dev Dashboard and install it.
2. Copy `.env.example` to `.env` and paste your Shopify and Correos keys.
3. Run `setup`. It tests both logins and says which key is wrong. It creates nothing.

Then, for each order:

| Command | What it does | Changes anything? |
|---|---|---|
| `check 1001` | Reads the order and lists every problem | No |
| `ship 1001` | Shows the address, service and weight | No |
| `ship 1001 --confirm` | Creates the shipment, saves the label PDF, adds tracking to Shopify | Yes |

### Safety rules

- **Nothing real by default.** Only `--confirm` creates a shipment.
- **Never two labels for one order.** A local record is written before the request is sent. If Correos does not answer, the tool stops and asks you to check with Correos. It never retries by itself.
- **A failure can be resumed.** If the shipment exists but the PDF or the Shopify step failed, running it again does only the missing step.
- **Few permissions.** The Shopify app needs `read_orders` and the read and write scopes for merchant-managed fulfillment orders. It cannot change products, prices or customers.
- **Keys stay on your computer.** They live in `.env`, which git ignores, and are removed from error messages. There is no server in the middle.
- **Customer data stays out of git.** Labels and records are ignored by git, and tests use made-up data.

### Why only Spain

Correos ships abroad, but this tool starts with what can be tested on real labels.

1. **Now:** mainland Spain and the Balearic Islands. No customs papers.
2. **Next:** Portugal and the rest of the EU. No customs papers, but other services, postcodes and phone formats.
3. **Later:** Canary Islands, Ceuta, Melilla and countries outside the EU. These need customs papers with the value and contents of the parcel, and a mistake can hold it at customs.

Orders for places that are not supported are stopped before a label is made.

## Milestones

1. Done: read an order and check the address, using made-up data.
2. Read the order from Shopify and build the shipment request without sending it.
3. Create one real label, with Martin's approval. Test the no-answer and resume cases first.
4. Add tracking to the Shopify order.
5. Add Portugal and the rest of the EU.

Each shop uses its own Correos contract and API credentials.
