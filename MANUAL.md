# Owner's manual

Run every command from inside this project folder.

## Preview before you publish

While writing, run:
```
npm run dev
```
Open http://localhost:4321. The page refreshes by itself every time you save a file, and draft posts are visible.

As a final check before publishing, run:
```
npm run preview
```
Open http://localhost:8787. This is the finished site served exactly the way Cloudflare will serve it, with the security headers switched on and no drafts. If something works in `dev` but breaks here, the security policy is usually the cause.

## Add photos

Everything comes from Lightroom; you never edit `photos.js` by hand.

1. In Lightroom's **Metadata** panel, fill in:
   - **Caption**: a plain description, used as alt text for screen readers ("Figure in a red jacket dwarfed by a turquoise ice cave").
   - **City** and **Country** in the **Image** section (not the Contact section, which is your own address).
   - **Keywords**: one per category, e.g. `travel, landscape`. Each keyword becomes a filter tab.
2. Export at high quality: JPEG quality 90 to 100, sRGB, full resolution (or at least 3000 px on the long edge). Set **Metadata** to "All Metadata", so the camera, lens and focal length come through with the caption, place and keywords. Don't use "All Except Camera & Camera Raw Info", which removes the camera details, or "Copyright Only", which strips the caption and keywords. Your GPS position and camera serial number stay private: the export never leaves your computer, and step 5 leaves them out of the web copies.
3. Export into `images/full/` (subfolders are fine). It is git-ignored, so originals never leave your computer.
4. Run `python3 -m pip install --user pillow` once, then `python3 optimise-images.py`.
5. The script makes a 1000 px grid image and a 2560 px lightbox image (converted to sRGB, all metadata including GPS removed), then rewrites `public/js/photos.js`, newest capture date first. It warns about any photo with no caption or keywords.
6. Check it with `npm run dev` (or `npm run preview`), then `git add -A`, commit, `git push`.

**Changing a photo:** edit it or its metadata in Lightroom, re-export it into `images/full/`, and run the script again.
**Removing a photo:** delete its `.webp` from both `public/images/thumb` and `public/images/large`, and its export from `images/full/` if it is still there, then run the script.
**Deleting originals:** once a photo is on the site it stays there even if you delete its export from `images/full/`; the script carries its details over from the existing list. Keep a backup of your originals somewhere else all the same: without the export you cannot change that photo's caption, place or keywords.

## Captions and keywords without Lightroom: photo-details.txt

For photos whose files carry no caption, place or keywords (or whose originals are gone), type them into `photo-details.txt` in the project folder. One photo per line, four parts separated by `|`:

```
dscf4681 | Fiery sunset over the rooftops of Seville | Seville, Spain | Travel, Street
```

- **name**: the filename without `.jpg`; capitals don't matter.
- **caption**: a short description of what is in the picture. Screen readers read it aloud and it shows in the lightbox. It cannot contain a `|`.
- **place** and **keywords**: keywords are separated by commas, and each becomes a filter tab.
- A part you leave empty is not changed. Text in this file wins over what is stored inside the photo.

After editing, run `python optimise-images.py`. It reports typos (a name with no photo, a line with too many parts) and lists photos that still have no caption or keywords. The file starts with the photos that were missing them.

Photos with no Lightroom date are now ordered by the camera's own timestamp.

## Categories

Categories are your Lightroom **Keywords**. Give a photo several and it appears under each tab. A new keyword gets its own tab automatically, with no HTML to edit. `Street Photography` becomes the tab "Street photography". The tab bar stays hidden until at least two categories are in use.

Every keyword on an exported photo becomes a tab, so keep private keywords (camera, people's names) off the site: in Lightroom, open **Metadata → Edit Keyword Tag** for that keyword and untick **Include on Export**. The **Category** field also works (words separated by spaces), but Keywords are the better habit.

## Write a journal post

Posts are plain text files in `src/content/journal/`. There is no list to update: the journal page, the post's own page and its filter tab are all made automatically.

1. Copy `src/content/journal/example-post.md` and rename it. The filename becomes the address, so `kyoto-in-the-rain.md` becomes `/posts/kyoto-in-the-rain.html`. Use lowercase and hyphens.
2. Fill in the details between the `---` lines (title, date, tag, teaser, cover). The example explains each one.
3. Write the post underneath. Leave a blank line between paragraphs, and use `**bold**`, `*italic*`, `## Subheading` and `[text](https://link)`.
4. Keep `draft: true` while writing, and preview with `npm run dev`. Remove that line when you're ready to publish.

If a detail is wrong (a missing title, a date in the wrong format, a cover that isn't a `.webp`), the build stops and names the file and field, so a broken post can never go live.

**Photos in posts:** export them into `images/full/journal/` and run `python3 optimise-images.py`. Photos in that folder are resized for the web but stay out of the portfolio. Then use the filename as `cover:`, or place one inside the text with `![description](/images/large/name.webp)`. Portfolio photos can be used in posts too.

## Edit text

- Bio and contact wording: `src/pages/contact.astro`
- Nav and footer: `src/layouts/Base.astro`. Change it once and every page updates.

## Email address

The address is assembled in the browser so it never appears in the page source. To change it, edit `data-user` and `data-domain` on the links in `src/layouts/Base.astro` and `src/pages/contact.astro`. Use an address on your own domain that forwards to your private inbox (Cloudflare Email Routing does this for free). Never type your personal address into the site.

## Add social links

All social links live in one list, `src/lib/socials.ts`. Each line is one link, for example:
```ts
{ label: 'Instagram', href: 'https://www.instagram.com/yourname' },
```
Add, remove or reorder lines and both the footer and the Contact page update. The security policy allows plain links like this.

## Your portrait

The Contact page shows a grey placeholder box until you add a photo of yourself.

1. Export the photo into `images/full/journal/` (that folder is resized for the web but kept out of the portfolio) and run `python3 optimise-images.py`. It prints the web filename, e.g. `me.webp`.
2. In `src/pages/contact.astro`, change the filename on the `<img>` line inside `<div class="portrait">`, leaving the `<div>` lines above and below it alone:
   ```html
   <div class="portrait">
     <img src="/images/thumb/me.webp" alt="Portrait of Ansaff Ashraff">
   </div>
   ```
   The address always starts with `/images/thumb/` (the web copy the script made), never `images/full/` (your originals, which are not published).
The box is 4:5 (upright), and the photo is cropped to fill it, so an upright photo works best.

## Photo grid size

The portfolio lays photos out in rows of equal height, so landscapes come out wider than portraits and nothing is cropped. One number controls the size: `--row-h` under `.plate-grid` in `public/css/style.css` (400px on a wide screen). Raise it for bigger tiles, lower it to fit more photos per row.

## Fonts

Mansalva (your name in the header), Space Grotesk (headings) and Hanken Grotesk (text). All are open source (SIL OFL) and live in `public/css/fonts`. Do not add commercial font files to this public repo unless their licence allows redistribution.

## If something looks wrong

- Old content showing: hard refresh, or test in a private window.
- A photo missing: run `python3 optimise-images.py` again and read its warnings.
- The build stops with an error: read the first line. It names the file and the field that is wrong.
- Deploy failed: Cloudflare dashboard, Workers and Pages, your project, Deployments, open the failed build log.
