/** Every section the app has, in default order. Only names and loaders: the views are lazy chunks. */
import { accessCatalog } from "./access/catalog";
import { adminCatalog } from "./admin/catalog";
import { backlogCatalog } from "./backlog/catalog";
import { inboxCatalog } from "./inbox/catalog";
import { awayCatalog } from "./away/catalog";
import { engineCatalog } from "./engine/catalog";
import { mealsCatalog } from "./meals/catalog";
import { shippedCatalog } from "./shipped/catalog";
import { devCatalog } from "./dev/catalog";
import { forecastCatalog } from "./forecast/catalog";
import { frontCatalog } from "./front/catalog";
import { goalsCatalog } from "./goals/catalog";
import { homeCatalog } from "./home/catalog";
import { meCatalog } from "./me/catalog";
import { networkCatalog } from "./network/catalog";
import { notesCatalog } from "./notes/catalog";
import { outdoorsCatalog } from "./outdoors/catalog";
import { gapsCatalog } from "./gaps/catalog";
import { instapaperCatalog } from "./instapaper/catalog";
import { booksCatalog } from "./books/catalog";
import { editionCatalog } from "./edition/catalog";
import { libraryCatalog } from "./library/catalog";
import { ordersCatalog } from "./orders/catalog";
import { parcelsCatalog } from "./parcels/catalog";
import { personCatalog } from "./person/catalog";
import { triageCatalog } from "./triage/catalog";
import type { SectionMeta } from "./types";
import { tripsCatalog } from "./trips/catalog";
import { upkeepCatalog } from "./upkeep/catalog";
import { ynabCatalog } from "./ynab/catalog";
import { whatsOnCatalog } from "./whatson/catalog";

import { mediaCatalog } from "./media/catalog";

export const catalog: SectionMeta[] = [
  ...frontCatalog,
  ...homeCatalog,
  ...outdoorsCatalog,
  ...meCatalog,
  ...upkeepCatalog,
  ...devCatalog,
  ...parcelsCatalog,
  ...ynabCatalog,
  ...libraryCatalog,
  ...whatsOnCatalog,
  ...forecastCatalog,
  ...goalsCatalog,
  ...tripsCatalog,
  ...networkCatalog,
  ...instapaperCatalog,
  ...notesCatalog,
  ...gapsCatalog,
  ...ordersCatalog,
  ...booksCatalog,
  ...editionCatalog,
  ...triageCatalog,
  ...personCatalog,
  ...adminCatalog,
  ...inboxCatalog,
  ...backlogCatalog,
  ...accessCatalog,
  ...mediaCatalog,
  ...engineCatalog,
  ...mealsCatalog,
  ...shippedCatalog,
  ...awayCatalog,
];
