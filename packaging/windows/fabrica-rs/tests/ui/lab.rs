use super::*;

#[test]
fn fixed_workflows_and_confirmations() {
    for visual in [false,true] {
        let action = Action::Dispatch(visual);
        let args = action.args().unwrap();
        assert!(args.contains(&REPO) && args.contains(&"main"));
        assert_eq!(args.last().copied(),Some(if visual {"suite=visual"} else {"suite=native"}));
        assert!(action.question().is_some());
    }
    assert!(Action::History.question().is_none());
    assert!(Action::Machines.question().is_none());
}

#[test]
fn only_virtualbox_uuids_are_accepted() {
    let vm="abcdef12-3456-7890-babc-def012345678";
    for bad in ["","--help","../vm","12345678-1234-1234-1234-1234567890az"] {
        assert!(Action::Start(bad.into()).args().is_err());
        assert!(Action::Restore(vm.into(),bad.into()).args().is_err());
    }
    let restore=Action::Restore(vm.into(),vm.into());
    assert_eq!(restore.args().unwrap(),vec!["snapshot",vm,"restore",vm]);
    assert!(restore.question().unwrap().contains("perdidas"));
    assert!(Action::Start(vm.into()).question().is_some());
    assert!(Action::Save(vm.into()).question().is_some());
}

#[test]
fn conclusions_come_from_github() {
    assert!(history("{}").is_err());
    assert!(history("[]").unwrap().contains("Nenhuma"));
    let text=history(r#"[{"databaseId":1,"status":"completed","conclusion":"failure"},{"databaseId":2,"status":"queued","conclusion":""}]"#).unwrap();
    assert!(text.contains("#1   failure") && text.contains("#2   queued"));
    assert!(!text.contains("success"));
}
