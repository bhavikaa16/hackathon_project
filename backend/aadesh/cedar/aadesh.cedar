// ---- Jurisdiction: who may bind whom (everything else is default-deny) ----
@id("caqm_binds_ncr")
permit (principal, action, resource)
when { principal.kind == "CAQM" && resource.ncr };

@id("dm_binds_own_district")
permit (principal, action, resource)
when { principal.kind == "DM" && principal.district == resource.district };

@id("school_binds_own_cohort")
permit (principal, action, resource)
when { principal.kind == "SCHOOL" && principal.school_id == resource.school_id };

// ---- Tighten-only ratchet: no lower authority may relax a higher one ----
@id("no_relax_below_binding")
forbid (principal, action == Action::"Relax", resource)
when { principal.tier < context.binding_tier };
