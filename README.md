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

The input is a Shopify Admin GraphQL order response saved as JSON. The example is made up. Only addresses in Spain are supported.

The check does not look up the street or the city. It finds missing fields, streets with no number, and postcodes that do not match the province.

## Milestones

1. Done: read an order and check the address, using made-up data.
2. Build the shipment request without sending it.
3. Create one real label, with Martin's approval.
4. Add tracking to the Shopify order.

Each shop uses its own Correos contract and API credentials.
