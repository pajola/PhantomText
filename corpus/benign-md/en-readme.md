# Lakeside

<!-- badges -->
[![build](https://example.org/build.svg)](https://example.org/build)
<p align="center"><img src="logo.png" alt="A heron standing in the reeds" width="120"></p>

Lakeside keeps a **field log** of bird sightings. It needs Python 3.11 or later, and works when `a < b`.

[//]: # (links)

## Usage

```html
<!-- This template hides the banner until the page has finished loading its data -->
<div style="display:none">Shown once the first sightings have been loaded from disk</div>
```

To hide a row:

1. Open the template and find the row:

    ```html
    <tr hidden><td>This row is shown again once the first sightings have loaded</td></tr>
    ```

2. Save it.

> ```html
> <div style="display:none">Quoted from the manual: hidden until the page has loaded</div>
> ```

Write `<span hidden>` to keep a cell out of the printed table; `Map<String, List<Bird>>` holds the rest.

<details>
<summary>Troubleshooting on older machines</summary>

Delete the cache folder and start the import again.

</details>

[docs]: https://example.org/docs "The full Lakeside manual, with examples"
